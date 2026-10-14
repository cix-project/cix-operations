defmodule SymphonyElixir.Codex.AppServer do
  @moduledoc """
  Minimal client for the Codex app-server JSON-RPC 2.0 stream over stdio.
  """

  require Logger
  alias SymphonyElixir.{Codex.DynamicTool, Config, PathSafety, SSH, StartupDiagnostics}

  @initialize_id 1
  @thread_start_id 2
  @turn_start_id 3
  @thread_name_set_id 4
  @port_line_bytes 1_048_576
  @max_stream_log_bytes 1_000
  @type session :: %{
          optional(:startup_context) => map(),
          port: port(),
          metadata: map(),
          approval_policy: String.t() | map(),
          approvals_reviewer: String.t() | nil,
          auto_approve_requests: boolean(),
          thread_sandbox: String.t(),
          turn_sandbox_policy: map(),
          thread_id: String.t(),
          workspace: Path.t(),
          worker_host: String.t() | nil,
          dynamic_tool_binding: map()
        }

  @spec run(Path.t(), String.t(), map(), keyword()) :: {:ok, map()} | {:error, term()}
  def run(workspace, prompt, issue, opts \\ []) do
    with {:ok, session} <- start_session(workspace, Keyword.put(opts, :issue, issue)) do
      try do
        run_turn(session, prompt, issue, opts)
      after
        stop_session(session)
      end
    end
  end

  @spec start_session(Path.t(), keyword()) :: {:ok, session()} | {:error, term()}
  def start_session(workspace, opts \\ []) do
    diagnostic_context =
      StartupDiagnostics.context(Keyword.get(opts, :issue), Keyword.get(opts, :attempt))

    worker_host = Keyword.get(opts, :worker_host)
    dynamic_tool_binding = DynamicTool.bind()
    dynamic_tool_binding = if SymphonyElixir.JobLifecycle.context(), do: Map.put(dynamic_tool_binding, :tool_specs, []), else: dynamic_tool_binding

    with {:ok, expanded_workspace} <- validate_workspace_cwd(workspace, worker_host),
         {:ok, port} <- start_port(expanded_workspace, worker_host, dynamic_tool_binding) do
      metadata = port_metadata(port, worker_host)

      with {:ok, session_policies} <- session_policies(expanded_workspace, worker_host),
           {:ok, thread_id} <-
             do_start_session(
               port,
               expanded_workspace,
               session_policies,
               dynamic_tool_binding,
               diagnostic_context
             ) do
        {:ok,
         %{
           port: port,
           metadata: metadata,
           startup_context: diagnostic_context,
           approval_policy: session_policies.approval_policy,
           approvals_reviewer: session_policies.approvals_reviewer,
           auto_approve_requests: session_policies.approval_policy == "never",
           thread_sandbox: session_policies.thread_sandbox,
           turn_sandbox_policy: session_policies.turn_sandbox_policy,
           thread_id: thread_id,
           workspace: expanded_workspace,
           worker_host: worker_host,
           dynamic_tool_binding: dynamic_tool_binding
         }}
      else
        {:error, reason} ->
          stop_port(port)
          {:error, reason}
      end
    end
  end

  @spec run_turn(session(), String.t(), map(), keyword()) :: {:ok, map()} | {:error, term()}
  def run_turn(
        %{
          port: port,
          metadata: metadata,
          approval_policy: approval_policy,
          auto_approve_requests: auto_approve_requests,
          turn_sandbox_policy: turn_sandbox_policy,
          thread_id: thread_id,
          workspace: workspace,
          dynamic_tool_binding: dynamic_tool_binding
        } = session,
        prompt,
        issue,
        opts \\ []
      ) do
    on_message = Keyword.get(opts, :on_message, &default_on_message/1)

    tool_executor =
      Keyword.get(opts, :tool_executor, fn tool, arguments ->
        DynamicTool.execute(tool, arguments, dynamic_tool_binding, issue: issue)
      end)

    case start_turn(
           port,
           thread_id,
           prompt,
           issue,
           workspace,
           approval_policy,
           turn_sandbox_policy,
           Map.get(session, :approvals_reviewer),
           Map.get(
             session,
             :startup_context,
             StartupDiagnostics.context(issue, Keyword.get(opts, :attempt))
           )
         ) do
      {:ok, turn_id} ->
        session_id = "#{thread_id}-#{turn_id}"
        Logger.info("Codex session started for #{issue_context(issue)} session_id=#{session_id}")

        emit_message(
          on_message,
          :session_started,
          %{
            session_id: session_id,
            thread_id: thread_id,
            turn_id: turn_id
          },
          metadata
        )

        case await_turn_completion(port, on_message, tool_executor, auto_approve_requests) do
          {:ok, result} ->
            Logger.info(
              "Codex session completed for #{issue_context(issue)} session_id=#{session_id}"
            )

            {:ok,
             %{
               result: result,
               session_id: session_id,
               thread_id: thread_id,
               turn_id: turn_id
             }}

          {:error, reason} ->
            Logger.warning(
              "Codex session ended with error for #{issue_context(issue)} session_id=#{session_id}: #{inspect(reason)}"
            )

            emit_message(
              on_message,
              :turn_ended_with_error,
              %{
                session_id: session_id,
                reason: reason
              },
              metadata
            )

            {:error, reason}
        end

      {:error, reason} ->
        Logger.error(
          "Codex session failed for #{issue_context(issue)}: #{inspect(StartupDiagnostics.result({:error, reason}))}"
        )

        emit_message(on_message, :startup_failed, %{reason: reason}, metadata)
        {:error, reason}
    end
  end

  @spec stop_session(session()) :: :ok
  def stop_session(%{port: port}) when is_port(port) do
    stop_port(port)
  end

  defp validate_workspace_cwd(workspace, nil) when is_binary(workspace) do
    expanded_workspace = Path.expand(workspace)
    expanded_root = Config.local_workspace_root()
    expanded_root_prefix = expanded_root <> "/"

    with {:ok, canonical_workspace} <- PathSafety.canonicalize(expanded_workspace),
         {:ok, canonical_root} <- PathSafety.canonicalize(expanded_root) do
      canonical_root_prefix = canonical_root <> "/"

      cond do
        canonical_workspace == canonical_root ->
          {:error, {:invalid_workspace_cwd, :workspace_root, canonical_workspace}}

        String.starts_with?(canonical_workspace <> "/", canonical_root_prefix) ->
          {:ok, canonical_workspace}

        String.starts_with?(expanded_workspace <> "/", expanded_root_prefix) ->
          {:error, {:invalid_workspace_cwd, :symlink_escape, expanded_workspace, canonical_root}}

        true ->
          {:error, {:invalid_workspace_cwd, :outside_workspace_root, canonical_workspace, canonical_root}}
      end
    else
      {:error, {:path_canonicalize_failed, path, reason}} ->
        {:error, {:invalid_workspace_cwd, :path_unreadable, path, reason}}
    end
  end

  defp validate_workspace_cwd(workspace, worker_host)
       when is_binary(workspace) and is_binary(worker_host) do
    cond do
      String.trim(workspace) == "" ->
        {:error, {:invalid_workspace_cwd, :empty_remote_workspace, worker_host}}

      String.contains?(workspace, ["\n", "\r", <<0>>]) ->
        {:error, {:invalid_workspace_cwd, :invalid_remote_workspace, worker_host, workspace}}

      true ->
        {:ok, workspace}
    end
  end

  defp start_port(workspace, nil, dynamic_tool_binding) do
    executable = System.find_executable("bash")

    if is_nil(executable) do
      {:error, :bash_not_found}
    else
      port =
        SymphonyElixir.JobLifecycle.open_port(
          {:spawn_executable, String.to_charlist(executable)},
          [
            :binary,
            :exit_status,
            :stderr_to_stdout,
            args: [~c"-lc", String.to_charlist(local_launch_command(dynamic_tool_binding))],
            cd: String.to_charlist(workspace),
            env: tracker_secret_port_env(dynamic_tool_binding),
            line: @port_line_bytes
          ]
        )

      {:ok, port}
    end
  end

  defp start_port(workspace, worker_host, dynamic_tool_binding) when is_binary(worker_host) do
    remote_command = remote_launch_command(workspace, dynamic_tool_binding)
    SSH.start_port(worker_host, remote_command, line: @port_line_bytes)
  end

  defp local_launch_command(dynamic_tool_binding) do
    [
      tracker_secret_unset_command(dynamic_tool_binding),
      "exec #{Config.settings!().codex.command}"
    ]
    |> Enum.reject(&is_nil/1)
    |> Enum.join(" && ")
  end

  defp remote_launch_command(workspace, dynamic_tool_binding) when is_binary(workspace) do
    [
      "cd #{shell_escape(workspace)}",
      tracker_secret_unset_command(dynamic_tool_binding),
      "exec #{Config.settings!().codex.command}"
    ]
    |> Enum.reject(&is_nil/1)
    |> Enum.join(" && ")
  end

  defp tracker_secret_port_env(dynamic_tool_binding) do
    dynamic_tool_binding.secret_environment_names
    |> valid_environment_names()
    |> Enum.map(fn name -> {String.to_charlist(name), false} end)
  end

  defp tracker_secret_unset_command(dynamic_tool_binding) do
    case dynamic_tool_binding.secret_environment_names |> valid_environment_names() do
      [] -> nil
      names -> "unset " <> Enum.join(names, " ")
    end
  end

  defp valid_environment_names(names) do
    Enum.filter(names, fn name ->
      is_binary(name) and String.match?(name, ~r/^[A-Za-z_][A-Za-z0-9_]*$/)
    end)
  end

  defp port_metadata(port, worker_host) when is_port(port) do
    base_metadata =
      case :erlang.port_info(port, :os_pid) do
        {:os_pid, os_pid} ->
          %{codex_app_server_pid: to_string(os_pid)}

        _ ->
          %{}
      end

    case worker_host do
      host when is_binary(host) -> Map.put(base_metadata, :worker_host, host)
      _ -> base_metadata
    end
  end

  defp send_initialize(port, diagnostic_context) do
    payload = %{
      "method" => "initialize",
      "id" => @initialize_id,
      "params" => %{
        "capabilities" => %{
          "experimentalApi" => true
        },
        "clientInfo" => %{
          "name" => "symphony-orchestrator",
          "title" => "Symphony Orchestrator",
          "version" => "0.1.0"
        }
      }
    }

    send_startup_message(port, payload, :initialize, diagnostic_context)

    with {:ok, _} <-
           await_startup_response(
             port,
             @initialize_id,
             :initialize,
             diagnostic_context,
             payload["params"]
           ) do
      send_message(port, %{"method" => "initialized", "params" => %{}})
      :ok
    end
  end

  defp session_policies(workspace, nil) do
    Config.codex_runtime_settings(workspace)
  end

  defp session_policies(workspace, worker_host) when is_binary(worker_host) do
    Config.codex_runtime_settings(workspace, remote: true)
  end

  defp do_start_session(
         port,
         workspace,
         session_policies,
         dynamic_tool_binding,
         diagnostic_context
       ) do
    case send_initialize(port, diagnostic_context) do
      :ok ->
        case start_thread(
               port,
               workspace,
               session_policies,
               dynamic_tool_binding,
               diagnostic_context
             ) do
          {:error, reason} -> {:error, {:startup_stage, :thread_start, reason}}
          result -> result
        end

      {:error, reason} ->
        {:error, {:startup_stage, :initialize, reason}}
    end
  end

  defp start_thread(
         port,
         workspace,
         %{approval_policy: approval_policy, thread_sandbox: thread_sandbox} = session_policies,
         dynamic_tool_binding,
         diagnostic_context
       ) do
    {sdk_config, selected_keys} = selected_sdk_config(port, workspace, diagnostic_context)
    payload = %{
      "method" => "thread/start",
      "id" => @thread_start_id,
      "params" =>
        %{
          "approvalPolicy" => approval_policy,
          "sandbox" => thread_sandbox,
          "cwd" => workspace,
          "dynamicTools" => dynamic_tool_binding.tool_specs,
          "config" => sdk_config
        }
        |> maybe_put_approvals_reviewer(Map.get(session_policies, :approvals_reviewer))
    }

    send_startup_message(port, payload, :thread_start, diagnostic_context)

    case await_startup_response(
           port,
           @thread_start_id,
           :thread_start,
           diagnostic_context,
           payload["params"]
         ) do
      {:ok, %{"thread" => thread_payload}} ->
        case thread_payload do
          %{"id" => thread_id} ->
            if confirm_selected_app_tools(port, thread_id, selected_keys, sdk_config, diagnostic_context),
              do: {:ok, thread_id}, else: {:error, {:selected_app_tools_receiving_unconfirmed, %{receiving: :unconfirmed}}}
          _ -> {:error, {:invalid_thread_payload, thread_payload}}
        end

      other ->
        other
    end
  end

  @selected_app_tools %{
    "connector_76869538009648d5b282a4bb21c3d157" => ["github.get_pr_info", "github.fetch_pr_patch"],
    "asdk_app_69a089a326dc8191b32a3f2553f5be2c" => ["linear.get_issue", "linear.list_comments"]
  }

  defp selected_sdk_config(port, workspace, diagnostic_context) do
    if SymphonyElixir.JobLifecycle.context() do
      params = %{"cwd" => workspace, "includeLayers" => false}
      send_startup_message(port, %{"method" => "config/read", "id" => 1001, "params" => params},
                           :read_mcp_configuration, diagnostic_context)
      with {:ok, %{"config" => config}} <-
             await_startup_response(port, 1001, :read_mcp_configuration, diagnostic_context, params),
           true <- is_map(config) and is_map(config["mcp_servers"]),
           {:ok, apps} <- read_selected_apps(port, nil, diagnostic_context, 1002),
           selected <- selected_app_keys(apps) do
        {builtin_app_overrides(config["apps"], selected, config["mcp_servers"]), selected}
      else
        _ -> raise "Existing SDK builtin app configuration is unconfirmed"
      end
    else
      {%{}, nil}
    end
  end

  defp read_selected_apps(port, thread_id, diagnostic_context, id) do
    params = %{"appIds" => Map.keys(@selected_app_tools), "includeTools" => true}
    params = if is_binary(thread_id), do: Map.put(params, "threadId", thread_id), else: params
    send_startup_message(port, %{"method" => "app/read", "id" => id, "params" => params},
                         :read_selected_apps, diagnostic_context)
    await_startup_response(port, id, :read_selected_apps, diagnostic_context, params)
  end

  defp selected_app_keys(%{"apps" => apps, "missingAppIds" => []}) do
    true = Enum.sort(Enum.map(apps, & &1["id"])) == Enum.sort(Map.keys(@selected_app_tools))
    Map.new(apps, fn app ->
      summaries = app["toolSummaries"]
      true = is_list(summaries)
      names = Enum.map(summaries, & &1["name"])
      true = Enum.all?(names, &is_binary/1) and length(names) == MapSet.size(MapSet.new(names))
      keys = Enum.map(Map.fetch!(@selected_app_tools, app["id"]), fn qualified ->
        terminal = qualified |> String.split(".") |> List.last()
        [tool] = Enum.filter(summaries, &(&1["name"] in [qualified, terminal]))
        true = tool["isReadOnly"] === true
        qualified
      end)
      {app["id"], keys}
    end)
  end

  defp builtin_app_overrides(current_apps, selected, servers) do
    apps = current_apps || %{}
    true = is_map(apps)
    apps = Map.update(apps, "_default", %{}, fn
      nil -> %{}
      entry -> entry
    end)
    apps = Map.new(apps, fn {id, entry} ->
      true = is_map(entry)
      {id, Map.put(entry, "enabled", false)}
    end)
    apps = Map.update(apps, "_default", %{"enabled" => false}, &Map.put(&1, "enabled", false))
    apps = Enum.reduce(selected, apps, fn {id, allowed}, acc ->
      entry = Map.get(acc, id, %{})
      tools = entry["tools"] || %{}
      true = is_map(tools)
      tools = Map.new(tools, fn {name, tool} ->
        true = is_map(tool)
        {name, Map.put(tool, "enabled", false)}
      end)
      tools = Enum.reduce(allowed, tools, fn name, configs ->
        Map.update(configs, name, %{"enabled" => true}, &Map.put(&1, "enabled", true))
      end)
      Map.put(acc, id, entry |> Map.put("enabled", true)
        |> Map.put("default_tools_enabled", false) |> Map.put("tools", tools))
    end)
    Enum.reduce(servers, %{"apps" => non_null_app_config(apps)}, fn {name, entry}, acc ->
      true = is_binary(name) and Regex.match?(~r/\A[A-Za-z0-9_-]{1,128}\z/, name)
      true = is_map(entry) and Enum.any?(["command", "url"], fn key ->
        is_binary(entry[key]) and entry[key] != "" end)
      Map.put(acc, "mcp_servers." <> name <> ".enabled", false)
    end)
  end

  defp non_null_app_config(config) do
    config
    |> Enum.reject(fn {key, value} ->
      is_nil(value) and key in ~w(approval_mode approvals_reviewer default_tools_approval_mode default_tools_enabled destructive_enabled enabled links omit_tools_from open_world_enabled tools)
    end)
    |> Map.new(fn {key, value} ->
      {key, if(is_map(value), do: non_null_app_config(value), else: value)}
    end)
  end

  defp confirm_selected_app_tools(_port, _thread, nil, _config, _context), do: true
  defp confirm_selected_app_tools(port, thread, expected, sdk_config, _context) do
    session = %{port: port, thread_id: thread}
    installed = provider_rpc(session, "app/installed", %{"threadId" => thread, "forceRefresh" => true})
    committed = selected_runtime_apps?(installed, expected)
    catalog =
      if committed do
        provider_rpc(session, "mcpServerStatus/list",
          %{"threadId" => thread, "serverName" => "codex_apps", "detail" => "full", "limit" => 1})
      else
        {:error, :committed_app_snapshot_unconfirmed}
      end
    projection = selected_runtime_tools(catalog, sdk_config)
    confirmed = committed and projection.confirmed
    log_selected_runtime_scope(installed, catalog, expected, confirmed, projection)
    confirmed
  rescue
    _ ->
      Logger.warning("Selected owned-thread runtime scope shape invalid; launch held")
      false
  end

  defp selected_runtime_apps?({:ok, %{"apps" => apps}}, expected) when is_list(apps) do
    ids = Enum.map(apps, & &1["id"])
    true = Enum.all?(ids, &is_binary/1) and length(ids) == MapSet.size(MapSet.new(ids))
    true = Enum.all?(apps, &(is_boolean(&1["enabled"]) and is_boolean(&1["callable"])))
    Enum.all?(Map.keys(expected), fn id ->
      Enum.count(apps, &(&1["id"] == id and &1["enabled"] === true and &1["callable"] === true)) == 1
    end) and
      Enum.all?(apps, &(Map.has_key?(expected, &1["id"]) or &1["callable"] === false))
  end
  defp selected_runtime_apps?(_, _), do: false

  # This is a source-derived policy projection, not an SDK per-tool scope receipt.
  # The immutable sdk_config is the same object sent in this thread/start request.
  defp selected_runtime_tools(catalog, sdk_config) do
    binding = %{
      proof_kind: "source_derived_policy_projection",
      thread_start_config_sha256: config_sha256(sdk_config),
      apps_policy_sha256: config_sha256(sdk_config["apps"])
    }
    projection = project_selected_runtime_tools(catalog, sdk_config)
    Map.merge(binding, projection)
  rescue
    _ -> %{confirmed: false, proof_kind: "source_derived_policy_projection",
           reason: "catalog_or_bound_policy_ambiguous"}
  end

  defp config_sha256(value),
    do: :crypto.hash(:sha256, Jason.encode!(value)) |> Base.encode16(case: :lower)

  defp project_selected_runtime_tools(
         {:ok, %{"data" => [server], "nextCursor" => nil}}, sdk_config) do
    expected = Map.new(for {app, names} <- @selected_app_tools, name <- names, do: {name, app})
    apps = sdk_config["apps"]
    true = bound_four_tool_policy?(apps)
    true = server["name"] == "codex_apps" and server["runtimeStatus"] == "connected"
    true = is_nil(server["toolsError"])
    tools = server["tools"]
    true = is_map(tools)

    # Evaluate every catalog entry. In particular, a different name with an
    # enabled title fallback must appear in projected and fail exact equality.
    projected = Enum.reduce(tools, %{}, fn {name, tool}, acc ->
      true = is_binary(name) and is_map(tool) and tool["name"] == name
      meta = tool["_meta"]
      true = is_map(meta) and is_binary(meta["connector_id"]) and meta["connector_id"] != ""
      true = meta["resource_name"] == name
      true = is_nil(tool["title"]) or is_binary(tool["title"])
      if projected_app_tool_enabled?(apps, meta["connector_id"], tool) and
           projected_model_visible?(meta) do
        Map.put(acc, name, tool)
      else
        acc
      end
    end)
    exact = Enum.sort(Map.keys(projected)) == Enum.sort(Map.keys(expected))
    identities = Enum.all?(projected, fn {name, tool} ->
      meta = tool["_meta"]
      annotations = tool["annotations"] || %{}
      meta["connector_id"] == Map.get(expected, name) and
        is_map(meta["_codex_apps"]) and is_map(annotations) and
        annotations["readOnlyHint"] === true and is_map(tool["inputSchema"]) and
        tool["inputSchema"]["type"] == "object"
    end)
    %{confirmed: exact and identities, bound_policy_confirmed: true,
      evaluated_tool_count: map_size(tools), projected_tool_count: map_size(projected),
      projected_extra_count: Enum.count(Map.keys(projected), &(not Map.has_key?(expected, &1))),
      expected_readonly_identity_confirmed: exact and identities,
      managed_constraints: "retained_may_further_deny",
      direct_per_tool_executable_enumeration: false}
  end
  defp project_selected_runtime_tools(_, _),
    do: %{confirmed: false, reason: "same_thread_catalog_unconfirmed"}

  defp bound_four_tool_policy?(apps) when is_map(apps) do
    defaults = apps["_default"]
    is_map(defaults) and defaults["enabled"] === false and
      Enum.all?(apps, fn
        {"_default", _} -> true
        {id, entry} ->
          is_map(entry) and
            if Map.has_key?(@selected_app_tools, id) do
              tools = entry["tools"]
              entry["enabled"] === true and entry["default_tools_enabled"] === false and
                is_map(tools) and
                Enum.all?(tools, fn {name, config} ->
                  is_binary(name) and is_map(config) and is_boolean(config["enabled"])
                end) and
                (tools |> Enum.filter(fn {_, config} -> config["enabled"] end)
                 |> Enum.map(&elem(&1, 0)) |> Enum.sort()) ==
                  Enum.sort(Map.fetch!(@selected_app_tools, id))
            else
              entry["enabled"] === false
            end
      end) and
      Enum.all?(Map.keys(@selected_app_tools), &Map.has_key?(apps, &1))
  end
  defp bound_four_tool_policy?(_), do: false

  defp projected_app_tool_enabled?(apps, id, tool) do
    case Map.get(apps, id) do
      nil -> false
      %{"enabled" => false} -> false
      %{"enabled" => true, "default_tools_enabled" => false, "tools" => tools} ->
        # SDK AppToolPolicyEvaluator: exact name first, then title; an explicit
        # false name entry also takes precedence over an enabled title entry.
        config = Map.get(tools, tool["name"]) || Map.get(tools, tool["title"])
        case config do
          nil -> false
          %{"enabled" => enabled} when is_boolean(enabled) -> enabled
          _ -> raise "Ambiguous bound tool policy"
        end
      _ -> raise "Ambiguous bound app policy"
    end
  end

  defp projected_model_visible?(meta) do
    visibility = case meta["ui"] do
      ui when is_map(ui) -> ui["visibility"]
      _ -> nil
    end
    if is_list(visibility), do: Enum.any?(visibility, &(&1 === "model")), else: true
  end

  defp log_selected_runtime_scope(installed, catalog, expected, confirmed, projection) do
    apps = case installed do {:ok, %{"apps" => items}} when is_list(items) -> items; _ -> [] end
    {servers, closed} = case catalog do
      {:ok, %{"data" => items, "nextCursor" => cursor}} when is_list(items) -> {items, is_nil(cursor)}
      _ -> {[], false}
    end
    rows = Enum.map(Enum.take(servers, 2), fn server ->
      tools = if is_map(server["tools"]), do: server["tools"], else: %{}
      selected = Enum.map(Enum.sort(Enum.flat_map(Map.values(@selected_app_tools), & &1)), fn name ->
        tool = Map.get(tools, name, %{})
        meta = tool["_meta"] || %{}
        annotations = tool["annotations"] || %{}
        %{name: name, present: Map.has_key?(tools, name), literal_name_join: tool["name"] == name and meta["resource_name"] == name,
          known_app_join: Map.has_key?(expected, meta["connector_id"]),
          readonly: annotations["readOnlyHint"] === true}
      end)
      %{known_server: server["name"] == "codex_apps", connected: server["runtimeStatus"] == "connected",
        tools_error_present: not is_nil(server["toolsError"]), tool_count: map_size(tools), selected: selected}
    end)
    selected_app_states = Enum.map(Enum.sort(Map.keys(expected)), fn id ->
      matches = Enum.filter(apps, &(&1["id"] == id))
      states = Enum.map(Enum.take(matches, 1), fn app ->
        %{enabled_present: Map.has_key?(app, "enabled"), callable_present: Map.has_key?(app, "callable"),
          enabled: if(is_boolean(app["enabled"]), do: app["enabled"], else: "invalid"),
          callable: if(is_boolean(app["callable"]), do: app["callable"], else: "invalid")}
      end)
      role = Map.fetch!(@selected_app_tools, id) |> hd() |> String.split(".") |> hd()
      %{app: role, matches: length(matches), states: states}
    end)
    shape = %{confirmed: confirmed, policy_projection: projection, selected_app_states: selected_app_states,
      committed_selected_apps: selected_runtime_apps?(installed, expected),
      installed_app_count: length(apps), other_callable_apps: Enum.count(apps, &(not Map.has_key?(expected, &1["id"]) and &1["callable"] === true)),
      server_count: length(servers), pagination_closed: closed, servers: rows}
    text = Jason.encode!(shape)
    true = byte_size(text) <= 4096
    Logger.info("Selected owned-thread runtime scope: " <> text)
  end

  defp start_turn(
         port,
         thread_id,
         prompt,
         issue,
         workspace,
         approval_policy,
         turn_sandbox_policy,
         approvals_reviewer,
         diagnostic_context
       ) do
    with {:ok, _} <- set_thread_name(port, thread_id, issue, diagnostic_context) do
      payload = %{
        "method" => "turn/start",
        "id" => @turn_start_id,
        "params" =>
          %{
            "threadId" => thread_id,
            "input" => [
              %{
                "type" => "text",
                "text" => prompt
              }
            ],
            "cwd" => workspace,
            "approvalPolicy" => approval_policy,
            "sandboxPolicy" => turn_sandbox_policy
          }
          |> maybe_put_approvals_reviewer(approvals_reviewer)
      }

      send_startup_message(port, payload, :turn_start, diagnostic_context)

      case await_startup_response(
             port,
             @turn_start_id,
             :turn_start,
             diagnostic_context,
             payload["params"]
           ) do
        {:ok, %{"turn" => %{"id" => turn_id}}} -> {:ok, turn_id}
        other -> other
      end
    end
  end

  defp maybe_put_approvals_reviewer(params, nil), do: params

  defp maybe_put_approvals_reviewer(params, reviewer),
    do: Map.put(params, "approvalsReviewer", reviewer)

  defp set_thread_name(port, thread_id, issue, diagnostic_context) do
    payload = %{
      "method" => "thread/name/set",
      "id" => @thread_name_set_id,
      "params" => %{
        "threadId" => thread_id,
        "name" => SymphonyElixir.PromptBuilder.session_title(issue)
      }
    }

    send_startup_message(port, payload, :name_set, diagnostic_context)

    await_startup_response(
      port,
      @thread_name_set_id,
      :name_set,
      diagnostic_context,
      payload["params"]
    )
  end

  defp await_turn_completion(port, on_message, tool_executor, auto_approve_requests) do
    receive_loop(
      port,
      on_message,
      Config.settings!().codex.turn_timeout_ms,
      "",
      tool_executor,
      auto_approve_requests
    )
  end

  defp receive_loop(
         port,
         on_message,
         timeout_ms,
         pending_line,
         tool_executor,
         auto_approve_requests
       ) do
    receive do
      {^port, {:data, {:eol, chunk}}} ->
        complete_line = pending_line <> to_string(chunk)

        handle_incoming(
          port,
          on_message,
          complete_line,
          timeout_ms,
          tool_executor,
          auto_approve_requests
        )

      {^port, {:data, {:noeol, chunk}}} ->
        receive_loop(
          port,
          on_message,
          timeout_ms,
          pending_line <> to_string(chunk),
          tool_executor,
          auto_approve_requests
        )

      {^port, {:exit_status, status}} ->
        {:error, {:port_exit, status}}
    after
      timeout_ms ->
        {:error, :turn_timeout}
    end
  end

  defp handle_incoming(port, on_message, data, timeout_ms, tool_executor, auto_approve_requests) do
    payload_string = to_string(data)

    case Jason.decode(payload_string) do
      {:ok, %{"method" => "turn/completed"} = payload} ->
        emit_turn_event(on_message, :turn_completed, payload, payload_string, port, payload)
        {:ok, :turn_completed}

      {:ok, %{"method" => "turn/failed", "params" => _} = payload} ->
        emit_turn_event(
          on_message,
          :turn_failed,
          payload,
          payload_string,
          port,
          Map.get(payload, "params")
        )

        {:error, {:turn_failed, Map.get(payload, "params")}}

      {:ok, %{"method" => "turn/cancelled", "params" => _} = payload} ->
        emit_turn_event(
          on_message,
          :turn_cancelled,
          payload,
          payload_string,
          port,
          Map.get(payload, "params")
        )

        {:error, {:turn_cancelled, Map.get(payload, "params")}}

      {:ok, %{"method" => method} = payload}
      when is_binary(method) ->
        handle_turn_method(
          port,
          on_message,
          payload,
          payload_string,
          method,
          timeout_ms,
          tool_executor,
          auto_approve_requests
        )

      {:ok, payload} ->
        emit_message(
          on_message,
          :other_message,
          %{
            payload: payload,
            raw: payload_string
          },
          metadata_from_message(port, payload)
        )

        receive_loop(port, on_message, timeout_ms, "", tool_executor, auto_approve_requests)

      {:error, _reason} ->
        log_non_json_stream_line(payload_string, "turn stream")

        if protocol_message_candidate?(payload_string) do
          emit_message(
            on_message,
            :malformed,
            %{
              payload: payload_string,
              raw: payload_string
            },
            metadata_from_message(port, %{raw: payload_string})
          )
        end

        receive_loop(port, on_message, timeout_ms, "", tool_executor, auto_approve_requests)
    end
  end

  defp emit_turn_event(on_message, event, payload, payload_string, port, payload_details) do
    emit_message(
      on_message,
      event,
      %{
        payload: payload,
        raw: payload_string,
        details: payload_details
      },
      metadata_from_message(port, payload)
    )
  end

  defp handle_turn_method(
         port,
         on_message,
         payload,
         payload_string,
         method,
         timeout_ms,
         tool_executor,
         auto_approve_requests
       ) do
    metadata = metadata_from_message(port, payload)

    case maybe_handle_approval_request(
           port,
           method,
           payload,
           payload_string,
           on_message,
           metadata,
           tool_executor,
           auto_approve_requests
         ) do
      :input_required ->
        emit_message(
          on_message,
          :turn_input_required,
          %{payload: payload, raw: payload_string},
          metadata
        )

        {:error, {:turn_input_required, payload}}

      :approved ->
        receive_loop(port, on_message, timeout_ms, "", tool_executor, auto_approve_requests)

      :approval_required ->
        emit_message(
          on_message,
          :approval_required,
          %{payload: payload, raw: payload_string},
          metadata
        )

        {:error, {:approval_required, payload}}

      :unhandled ->
        if needs_input?(method, payload) do
          emit_message(
            on_message,
            :turn_input_required,
            %{payload: payload, raw: payload_string},
            metadata
          )

          {:error, {:turn_input_required, payload}}
        else
          emit_message(
            on_message,
            :notification,
            %{
              payload: payload,
              raw: payload_string
            },
            metadata
          )

          Logger.debug("Codex notification: #{inspect(method)}")
          receive_loop(port, on_message, timeout_ms, "", tool_executor, auto_approve_requests)
        end
    end
  end

  defp maybe_handle_approval_request(
         port,
         "item/commandExecution/requestApproval",
         %{"id" => id} = payload,
         payload_string,
         on_message,
         metadata,
         _tool_executor,
         auto_approve_requests
       ) do
    approve_or_require(
      port,
      id,
      "acceptForSession",
      payload,
      payload_string,
      on_message,
      metadata,
      auto_approve_requests
    )
  end

  defp maybe_handle_approval_request(
         port,
         "item/tool/call",
         %{"id" => id, "params" => params} = payload,
         payload_string,
         on_message,
         metadata,
         tool_executor,
         _auto_approve_requests
       ) do
    tool_name = tool_call_name(params)
    arguments = tool_call_arguments(params)

    result =
      tool_name
      |> then(fn tool ->
        SymphonyElixir.JobLifecycle.remote_call(tool, arguments, fn -> tool_executor.(tool, arguments) end)
      end)
      |> normalize_dynamic_tool_result()

    send_message(port, %{
      "id" => id,
      "result" => result
    })

    event =
      case result do
        %{"success" => true} -> :tool_call_completed
        _ when is_nil(tool_name) -> :unsupported_tool_call
        _ -> :tool_call_failed
      end

    emit_message(on_message, event, %{payload: payload, raw: payload_string}, metadata)

    :approved
  end

  defp maybe_handle_approval_request(
         port,
         "execCommandApproval",
         %{"id" => id} = payload,
         payload_string,
         on_message,
         metadata,
         _tool_executor,
         auto_approve_requests
       ) do
    approve_or_require(
      port,
      id,
      "approved_for_session",
      payload,
      payload_string,
      on_message,
      metadata,
      auto_approve_requests
    )
  end

  defp maybe_handle_approval_request(
         port,
         "applyPatchApproval",
         %{"id" => id} = payload,
         payload_string,
         on_message,
         metadata,
         _tool_executor,
         auto_approve_requests
       ) do
    approve_or_require(
      port,
      id,
      "approved_for_session",
      payload,
      payload_string,
      on_message,
      metadata,
      auto_approve_requests
    )
  end

  defp maybe_handle_approval_request(
         port,
         "item/fileChange/requestApproval",
         %{"id" => id} = payload,
         payload_string,
         on_message,
         metadata,
         _tool_executor,
         auto_approve_requests
       ) do
    approve_or_require(
      port,
      id,
      "acceptForSession",
      payload,
      payload_string,
      on_message,
      metadata,
      auto_approve_requests
    )
  end

  defp maybe_handle_approval_request(
         port,
         "item/tool/requestUserInput",
         %{"id" => id, "params" => params} = payload,
         payload_string,
         on_message,
         metadata,
         _tool_executor,
         auto_approve_requests
       ) do
    maybe_auto_answer_tool_request_user_input(
      port,
      id,
      params,
      payload,
      payload_string,
      on_message,
      metadata,
      auto_approve_requests
    )
  end

  defp maybe_handle_approval_request(
         _port,
         _method,
         _payload,
         _payload_string,
         _on_message,
         _metadata,
         _tool_executor,
         _auto_approve_requests
       ) do
    :unhandled
  end

  defp normalize_dynamic_tool_result(%{"success" => success} = result) when is_boolean(success) do
    output =
      case Map.get(result, "output") do
        existing_output when is_binary(existing_output) -> existing_output
        _ -> dynamic_tool_output(result)
      end

    content_items =
      case Map.get(result, "contentItems") do
        existing_items when is_list(existing_items) -> existing_items
        _ -> dynamic_tool_content_items(output)
      end

    result
    |> Map.put("output", output)
    |> Map.put("contentItems", content_items)
  end

  defp normalize_dynamic_tool_result(result) do
    %{
      "success" => false,
      "output" => inspect(result),
      "contentItems" => dynamic_tool_content_items(inspect(result))
    }
  end

  defp dynamic_tool_output(%{"contentItems" => [%{"text" => text} | _]}) when is_binary(text),
    do: text

  defp dynamic_tool_output(result), do: Jason.encode!(result, pretty: true)

  defp dynamic_tool_content_items(output) when is_binary(output) do
    [
      %{
        "type" => "inputText",
        "text" => output
      }
    ]
  end

  defp approve_or_require(
         port,
         id,
         decision,
         payload,
         payload_string,
         on_message,
         metadata,
         true
       ) do
    send_message(port, %{"id" => id, "result" => %{"decision" => decision}})

    emit_message(
      on_message,
      :approval_auto_approved,
      %{payload: payload, raw: payload_string, decision: decision},
      metadata
    )

    :approved
  end

  defp approve_or_require(
         _port,
         _id,
         _decision,
         _payload,
         _payload_string,
         _on_message,
         _metadata,
         false
       ) do
    :approval_required
  end

  defp maybe_auto_answer_tool_request_user_input(
         port,
         id,
         params,
         payload,
         payload_string,
         on_message,
         metadata,
         true
       ) do
    case tool_request_user_input_approval_answers(params) do
      {:ok, answers, decision} ->
        send_message(port, %{"id" => id, "result" => %{"answers" => answers}})

        emit_message(
          on_message,
          :approval_auto_approved,
          %{payload: payload, raw: payload_string, decision: decision},
          metadata
        )

        :approved

      :error ->
        :input_required
    end
  end

  defp maybe_auto_answer_tool_request_user_input(
         _port,
         _id,
         _params,
         _payload,
         _payload_string,
         _on_message,
         _metadata,
         false
       ),
       do: :input_required

  defp tool_request_user_input_approval_answers(%{"questions" => questions})
       when is_list(questions) do
    answers =
      Enum.reduce_while(questions, %{}, fn question, acc ->
        case tool_request_user_input_approval_answer(question) do
          {:ok, question_id, answer_label} ->
            {:cont, Map.put(acc, question_id, %{"answers" => [answer_label]})}

          :error ->
            {:halt, :error}
        end
      end)

    case answers do
      :error -> :error
      answer_map when map_size(answer_map) > 0 -> {:ok, answer_map, "Approve this Session"}
      _ -> :error
    end
  end

  defp tool_request_user_input_approval_answers(_params), do: :error

  defp tool_request_user_input_approval_answer(%{"id" => question_id, "options" => options})
       when is_binary(question_id) and is_list(options) do
    if String.starts_with?(question_id, "mcp_tool_call_approval_") do
      case tool_request_user_input_approval_option_label(options) do
        nil -> :error
        answer_label -> {:ok, question_id, answer_label}
      end
    else
      :error
    end
  end

  defp tool_request_user_input_approval_answer(_question), do: :error

  defp tool_request_user_input_approval_option_label(options) do
    options
    |> Enum.map(&tool_request_user_input_option_label/1)
    |> Enum.reject(&is_nil/1)
    |> case do
      labels ->
        Enum.find(labels, &(&1 == "Approve this Session")) ||
          Enum.find(labels, &(&1 == "Approve Once")) ||
          Enum.find(labels, &approval_option_label?/1)
    end
  end

  defp tool_request_user_input_option_label(%{"label" => label}) when is_binary(label), do: label
  defp tool_request_user_input_option_label(_option), do: nil

  defp approval_option_label?(label) when is_binary(label) do
    normalized_label =
      label
      |> String.trim()
      |> String.downcase()

    String.starts_with?(normalized_label, "approve") or
      String.starts_with?(normalized_label, "allow")
  end

  defp send_startup_message(port, payload, stage, context) do
    StartupDiagnostics.observe(stage, :send, context, port, payload["params"], nil, fn ->
      send_message(port, payload)
    end)
  end

  defp await_startup_response(port, request_id, stage, context, params) do
    timeout_ms = Config.settings!().codex.read_timeout_ms

    result = StartupDiagnostics.observe(stage, :response, context, port, params, timeout_ms, fn ->
      with_timeout_response(port, request_id, timeout_ms, "")
    end)

    case {stage, result, SymphonyElixir.JobLifecycle.context()} do
      {:thread_start, {:error, {:response_error, %{"message" => message}}}, %{issue_id: issue_id}}
          when is_binary(message) and issue_id in
            ["32f25387-085c-43f2-99ad-dba4ff28692c", "73eaf815-7a67-4d60-8ebf-5b6545f75d16"] ->
        safe = message
          |> String.replace(~r/https?:\/\/[^\s]+/i, "<redacted-url>")
          |> String.replace(~r/(?:Bearer|token|secret|api[_-]?key|password)[\s=:]+[^\s,;]+/i, "<redacted-credential>")
          |> String.replace(~r/[A-Za-z0-9_-]{32,}/, "<redacted-value>")
          |> String.slice(0, 512)
        Logger.warning("Selected SDK thread/start error: " <> safe)
      _ -> :ok
    end
    result
  end

  defp with_timeout_response(port, request_id, timeout_ms, pending_line) do
    receive do
      {^port, {:data, {:eol, chunk}}} ->
        complete_line = pending_line <> to_string(chunk)
        handle_response(port, request_id, complete_line, timeout_ms)

      {^port, {:data, {:noeol, chunk}}} ->
        with_timeout_response(port, request_id, timeout_ms, pending_line <> to_string(chunk))

      {^port, {:exit_status, status}} ->
        {:error, {:port_exit, status}}
    after
      timeout_ms ->
        {:error, :response_timeout}
    end
  end

  defp handle_response(port, request_id, data, timeout_ms) do
    payload = to_string(data)

    case Jason.decode(payload) do
      {:ok, %{"id" => ^request_id, "error" => error}} ->
        {:error, {:response_error, error}}

      {:ok, %{"id" => ^request_id, "result" => result}} ->
        {:ok, result}

      {:ok, %{"id" => ^request_id} = response_payload} ->
        {:error, {:response_error, response_payload}}

      {:ok, %{} = _other} ->
        Logger.debug("Ignoring message while waiting for startup response")
        with_timeout_response(port, request_id, timeout_ms, "")

      {:error, _} ->
        Logger.debug("Ignoring non-JSON line while waiting for startup response")
        with_timeout_response(port, request_id, timeout_ms, "")
    end
  end

  defp log_non_json_stream_line(data, stream_label) do
    text =
      data
      |> to_string()
      |> String.trim()
      |> String.slice(0, @max_stream_log_bytes)

    if text != "" do
      if String.match?(text, ~r/\b(error|warn|warning|failed|fatal|panic|exception)\b/i) do
        Logger.warning("Codex #{stream_label} output: #{text}")
      else
        Logger.debug("Codex #{stream_label} output: #{text}")
      end
    end
  end

  defp protocol_message_candidate?(data) do
    data
    |> to_string()
    |> String.trim_leading()
    |> String.starts_with?("{")
  end

  defp issue_context(%{id: issue_id, identifier: identifier}) do
    "issue_id=#{issue_id} issue_identifier=#{identifier}"
  end

  defp stop_port(port) when is_port(port) do
    case :erlang.port_info(port) do
      :undefined ->
        :ok

      _ ->
        try do
          Port.close(port)
          :ok
        rescue
          ArgumentError ->
            :ok
        end
    end
  end

  defp emit_message(on_message, event, details, metadata) when is_function(on_message, 1) do
    message =
      metadata
      |> Map.merge(details)
      |> Map.put(:event, event)
      |> Map.put(:timestamp, DateTime.utc_now())

    on_message.(message)
  end

  defp metadata_from_message(port, payload) do
    port |> port_metadata(nil) |> maybe_set_usage(payload)
  end

  defp maybe_set_usage(metadata, payload) when is_map(payload) do
    usage = Map.get(payload, "usage") || Map.get(payload, :usage)

    if is_map(usage) do
      Map.put(metadata, :usage, usage)
    else
      metadata
    end
  end

  defp maybe_set_usage(metadata, _payload), do: metadata

  defp shell_escape(value) when is_binary(value) do
    "'" <> String.replace(value, "'", "'\"'\"'") <> "'"
  end

  defp default_on_message(_message), do: :ok

  defp tool_call_name(params) when is_map(params) do
    case Map.get(params, "tool") || Map.get(params, :tool) || Map.get(params, "name") ||
           Map.get(params, :name) do
      name when is_binary(name) ->
        case String.trim(name) do
          "" -> nil
          trimmed -> trimmed
        end

      _ ->
        nil
    end
  end

  defp tool_call_name(_params), do: nil

  defp tool_call_arguments(params) when is_map(params) do
    Map.get(params, "arguments") || Map.get(params, :arguments) || %{}
  end

  defp tool_call_arguments(_params), do: %{}

  defp send_message(port, message) do
    line = Jason.encode!(message) <> "\n"
    Port.command(port, line)
  end

  defp needs_input?("mcpServer/elicitation/request", payload) when is_map(payload), do: true

  defp needs_input?(method, payload)
       when is_binary(method) and is_map(payload) do
    String.starts_with?(method, "turn/") && input_required_method?(method, payload)
  end

  defp needs_input?(_method, _payload), do: false

  defp input_required_method?(method, payload) when is_binary(method) do
    method in [
      "turn/input_required",
      "turn/needs_input",
      "turn/need_input",
      "turn/request_input",
      "turn/request_response",
      "turn/provide_input",
      "turn/approval_required"
    ] || request_payload_requires_input?(payload)
  end

  defp request_payload_requires_input?(payload) do
    params = Map.get(payload, "params")
    needs_input_field?(payload) || needs_input_field?(params)
  end

  defp needs_input_field?(payload) when is_map(payload) do
    Map.get(payload, "requiresInput") == true or
      Map.get(payload, "needsInput") == true or
      Map.get(payload, "input_required") == true or
      Map.get(payload, "inputRequired") == true or
      Map.get(payload, "type") == "input_required" or
      Map.get(payload, "type") == "needs_input"
  end

  defp needs_input_field?(_payload), do: false


  @doc "Receive a verdict from the actual independent worker's completed SDK turn."
  @spec authenticated_review(map(), map(), map()) :: {:ok, map()} | {:hold, term()}
  def authenticated_review(session, turn_session, record) do
    context = SymphonyElixir.JobLifecycle.context()
    config = context.binding.config
    expected_command = config.native_review_command
    with true <- context.issue_id == "73eaf815-7a67-4d60-8ebf-5b6545f75d16",
         {:connected, owner} <- Port.info(session.port, :connected),
         true <- owner == self(),
         {:ok, %{"thread" => thread}, request_id} <- provider_rpc_observed(session, "thread/read",
           %{"threadId" => session.thread_id, "includeTurns" => true}),
         true <- thread["id"] == session.thread_id,
         %{"status" => "completed", "items" => items} = turn <-
           Enum.find(thread["turns"], &(&1["id"] == turn_session.turn_id)),
         true <- is_list(items),
         command when is_map(command) <- Enum.find(items, fn item ->
           item["type"] == "commandExecution" && item["exitCode"] == 0 &&
             item["status"] == "completed" &&
             item["command"] in [expected_command, "/bin/bash -lc '" <> expected_command <> "'",
                                "/usr/bin/bash -lc '" <> expected_command <> "'"]
         end),
         true <- is_binary(command["aggregatedOutput"]) &&
                 String.contains?(command["aggregatedOutput"], "ACTUAL_FROZEN_NATIVE_REVIEW_PASS"),
         %{"text" => text} <- Enum.find(Enum.reverse(items), &(&1["type"] == "agentMessage")),
         {:ok, verdict} <- Jason.decode(String.trim(text)),
         true <- verdict["verdict"] == "PASS" &&
                 verdict["candidate_sha256"] == record["candidate_sha256"] do
      evidence = %{"thread_id" => session.thread_id, "turn_id" => turn["id"],
        "request_id" => request_id, "command_id" => command["id"],
        "command_output_sha256" => canonical_digest(command["aggregatedOutput"]),
        "candidate_sha256" => record["candidate_sha256"], "head_sha" => record["candidate"]["head_sha"]}
      review = %{"candidate_sha256" => record["candidate_sha256"],
        "reviewer" => "CIX-142:" <> session.thread_id, "verdict" => "PASS",
        "evidence_revision" => record["candidate"]["head_sha"],
        "review_receipt_sha256" => canonical_digest(evidence), "received" => true}
      {:ok, %{owner: owner, port: session.port, thread_id: session.thread_id,
        turn_id: turn_session.turn_id, generation: context.generation,
        review: review, evidence: evidence}}
    else
      why -> {:hold, {:actual_independent_sdk_review_unconfirmed, why}}
    end
  rescue
    _ -> {:hold, :actual_independent_sdk_review_unreadable}
  end

  defp canonical_digest(value), do: :crypto.hash(:sha256, Jason.encode!(value)) |> Base.encode16(case: :lower)

  @doc "Bind the existing authenticated GitHub MCP route on this owned worker session."
  def bind_github_provider(session, server, operations \\ [:get_pr_info, :merge_pull_request])
  def bind_github_provider(%{port: port, thread_id: thread_id} = session, server, operations)
      when is_port(port) and is_binary(thread_id) and is_binary(server) and server != "" do
    with {:ok, %{"apps" => apps}} <-
           provider_rpc(session, "app/installed", %{"threadId" => thread_id}),
         true <- Enum.any?(apps, &(&1["id"] == "connector_76869538009648d5b282a4bb21c3d157" &&
                                    &1["enabled"] == true && &1["callable"] == true)),
         {:ok, %{"data" => [catalog], "nextCursor" => nil}} <-
           provider_rpc(session, "mcpServerStatus/list",
             %{"threadId" => thread_id, "serverName" => server,
               "detail" => "toolsAndAuthOnly", "limit" => 1}),
         true <- catalog["name"] == server && is_nil(catalog["toolsError"]),
         tools when is_map(tools) <- catalog["tools"],
         {:ok, selected} <- select_github_tools(tools, operations) do
      {:ok, %{session: session, server: server, tools: selected}}
    else
      why -> {:hold, {:existing_github_route_unbound, why}}
    end
  end

  def bind_github_provider(_, _, _), do: {:hold, :owned_provider_session_unbound}

  @doc "Execute only a tool discovered on the existing bound GitHub route."
  def github_provider_call(%{session: session, server: server, tools: tools}, operation, arguments)
      when operation in [:get_pr_info, :merge_pull_request] and is_map(arguments) do
    with tool when is_binary(tool) <- tools[operation],
         true <- arguments["repository_full_name"] == "cix-project/cix-operations",
         number when is_integer(number) and number > 0 <- arguments["pr_number"],
         :ok <- validate_provider_operation(operation, arguments) do
      SymphonyElixir.JobLifecycle.remote_call(tool, arguments, fn ->
        case provider_rpc_observed(session, "mcpServer/tool/call",
               %{"server" => server, "threadId" => session.thread_id,
                 "tool" => tool, "arguments" => arguments}) do
          {:ok, response, request_id} ->
            result = %{"success" => response["isError"] != true, "provider_result" => response}
            case SymphonyElixir.JobLifecycle.provider_observation(tool, request_id, result, session.port, session.thread_id) do
              :ok -> result
              why -> %{"success" => false, "provider_outcome" => "UNKNOWN", "reason" => inspect(why)}
            end
          {:error, why, request_id} when operation == :merge_pull_request ->
            readback_after_unknown_merge(session, server, tools, tool, request_id, arguments, why)
          {:error, why, _request_id} ->
            %{"success" => false, "provider_outcome" => "UNKNOWN", "reason" => inspect(why)}
        end
      end)
    else
      why -> {:hold, {:provider_operation_unbound, why}}
    end
  end

  def github_provider_call(_, _, _), do: {:hold, :provider_operation_not_selected}

  defp validate_provider_operation(:get_pr_info, arguments) do
    if (Map.keys(arguments) |> Enum.sort()) == ["pr_number", "repository_full_name"],
      do: :ok, else: {:error, :unexpected_read_parameters}
  end

  defp validate_provider_operation(:merge_pull_request, arguments) do
    if arguments["merge_method"] == "merge" &&
         Regex.match?(~r/\A[0-9a-f]{40}\z/, arguments["expected_head_sha"] || "") &&
         (Map.keys(arguments) |> Enum.sort()) ==
           ["expected_head_sha", "merge_method", "pr_number", "repository_full_name"],
      do: :ok, else: {:error, :normal_expected_head_merge_required}
  end

  defp select_github_tools(tools, operations) do
    Enum.reduce_while(operations, {:ok, %{}}, fn operation, {:ok, found} ->
      suffix = "github." <> Atom.to_string(operation)
      matches =
        Enum.filter(tools, fn {name, definition} ->
          is_binary(name) && name == suffix &&
            is_map(definition["inputSchema"]) &&
            definition["inputSchema"]["properties"]["repository_full_name"] != nil &&
            definition["inputSchema"]["properties"]["pr_number"] != nil
        end)
      case matches do
        [{name, _}] -> {:cont, {:ok, Map.put(found, operation, name)}}
        _ -> {:halt, {:hold, {:github_tool_not_uniquely_discovered, operation}}}
      end
    end)
  end

  @doc "Finite RPC on the already-owned app-server port; never creates another agent."
  def provider_rpc(%{port: port}, method, params)
      when is_port(port) and method in ["app/installed", "mcpServerStatus/list", "mcpServer/tool/call", "thread/read"] do
    case provider_rpc_observed(%{port: port}, method, params) do
      {:ok, result, _id} -> {:ok, result}
      {:error, why, _id} -> {:error, why}
    end
  end

  @spec provider_receiving(map(), map()) :: {:ok, map()} | {:error, term()}
  def provider_receiving(launch, result), do: SymphonyElixir.JobLifecycle.provider_receiving(launch, result)

  defp provider_rpc_observed(%{port: port}, method, params) do
    id = "cix-provider-" <> Integer.to_string(System.unique_integer([:positive]))
    timeout = min(30_000, Config.settings!().codex.read_timeout_ms)
    send_message(port, %{"id" => id, "method" => method, "params" => params})
    case provider_response(port, id, System.monotonic_time(:millisecond) + timeout, "") do
      {:ok, result} -> {:ok, result, id}
      {:error, why} -> {:error, why, id}
    end
  end

  defp readback_after_unknown_merge(session, server, tools, original_tool, original_request, arguments, original_reason) do
    read = %{"repository_full_name" => arguments["repository_full_name"], "pr_number" => arguments["pr_number"]}
    with {:ok, response, readback_id} <- provider_rpc_observed(session, "mcpServer/tool/call",
           %{"server" => server, "threadId" => session.thread_id,
             "tool" => tools[:get_pr_info], "arguments" => read}),
         {:ok, observed} <- provider_data(response),
         true <- observed["head_sha"] == arguments["expected_head_sha"] &&
                 observed["merged"] == true && observed["state"] == "closed",
         true <- Regex.match?(~r/\A[0-9a-f]{40}\z/, observed["merge_commit_sha"] || ""),
         result <- %{"success" => true, "provider_outcome" => "RESOLVED_READBACK",
                     "provider_result" => response},
         :ok <- SymphonyElixir.JobLifecycle.provider_observation(original_tool, original_request, result,
                   session.port, session.thread_id,
                   %{"receiving_kind" => "authoritative_readback", "readback_request_id" => readback_id,
                     "readback_receiving_sha256" => :crypto.hash(:sha256, Jason.encode!(observed)) |> Base.encode16(case: :lower)}) do
      result
    else
      why -> %{"success" => false, "provider_outcome" => "UNKNOWN",
               "reason" => inspect({original_reason, why})}
    end
  end

  @doc "Decode the actual connected provider response; no inferred fields."
  @spec provider_data(map()) :: {:ok, map()} | {:error, term()}
  def provider_data(%{"structuredContent" => data}) when is_map(data), do: {:ok, data}
  def provider_data(%{"content" => content}) when is_list(content) do
    case Enum.find(content, &(is_map(&1) && &1["type"] == "text" && is_binary(&1["text"]))) do
      %{"text" => text} ->
        case Jason.decode(text) do
          {:ok, data} when is_map(data) -> {:ok, data}
          _ -> {:error, :provider_response_not_structured}
        end
      _ -> {:error, :provider_response_not_structured}
    end
  end
  def provider_data(_), do: {:error, :provider_response_not_structured}

  defp provider_response(port, id, deadline, pending) do
    remaining = deadline - System.monotonic_time(:millisecond)
    if remaining <= 0 do
      {:error, :provider_rpc_deadline}
    else
      receive do
        {^port, {:data, {:noeol, bytes}}} ->
          next = pending <> to_string(bytes)
          if byte_size(next) <= 8_388_608,
            do: provider_response(port, id, deadline, next),
            else: {:error, :provider_rpc_frame_limit}
        {^port, {:data, {:eol, bytes}}} ->
          case Jason.decode(pending <> to_string(bytes)) do
            {:ok, %{"id" => ^id, "result" => result}} -> {:ok, result}
            {:ok, %{"id" => ^id, "error" => error}} -> {:error, {:provider_rpc_error, error}}
            {:ok, %{"id" => request_id, "method" => method}} ->
              # A new approval/elicitation is a real pending requirement, not permission to bypass it.
              {:error, {:provider_rpc_requires_client_response, method, request_id}}
            _ -> provider_response(port, id, deadline, "")
          end
        {^port, {:exit_status, status}} -> {:error, {:provider_port_exit, status}}
      after
        remaining -> {:error, :provider_rpc_deadline}
      end
    end
  end

end
