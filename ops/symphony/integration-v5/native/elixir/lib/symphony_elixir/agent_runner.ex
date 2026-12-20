defmodule SymphonyElixir.AgentRunner do
  @moduledoc """
  Executes a single tracker work item in its workspace with Codex.
  """

  require Logger
  alias SymphonyElixir.Codex.AppServer
  alias SymphonyElixir.{Config, PromptBuilder, StartupDiagnostics, Tracker, Workspace}
  alias SymphonyElixir.Tracker.Issue

  @type worker_host :: String.t() | nil

  @doc false
  @spec continue_with_issue_for_test(Issue.t(), ([String.t()] -> term())) ::
          {:continue, Issue.t()} | {:done, Issue.t()} | {:error, term()}
  def continue_with_issue_for_test(%Issue{} = issue, issue_state_fetcher)
      when is_function(issue_state_fetcher, 1) do
    continue_with_issue?(issue, issue_state_fetcher)
  end

  @spec run(map(), pid() | nil, keyword()) :: :ok | no_return()
  def run(issue, codex_update_recipient \\ nil, opts \\ []) do
    # The orchestrator owns host retries so one worker lifetime never hops machines.
    worker_host =
      selected_worker_host(Keyword.get(opts, :worker_host), Config.settings!().worker.ssh_hosts)

    Logger.info("Starting agent run for #{issue_context(issue)} worker_host=#{worker_host_for_log(worker_host)}")

    case run_on_worker_host(issue, codex_update_recipient, opts, worker_host) do
      :ok ->
        :ok

      {:error, reason} ->
        if is_pid(codex_update_recipient),
          do: send(codex_update_recipient, {:agent_failure, issue.id, reason})

        if Keyword.get(opts, :durable_failure_enabled, false) do
          Logger.error("Agent run failed for #{issue_context(issue)}; durable failure reconciliation required")

          raise RuntimeError, "Agent run failed; durable failure reconciliation required"
        else
          Logger.error("Agent run failed for #{issue_context(issue)}: #{inspect(StartupDiagnostics.result({:error, reason}))}")
          raise RuntimeError, "Agent run failed for #{issue_context(issue)}: #{inspect(reason)}"
        end
    end
  end

  defp run_on_worker_host(issue, recipient, opts, nil) do
    SymphonyElixir.JobLifecycle.within_worker(issue, recipient, fn ->
      run_on_worker_host_bound(issue, recipient, opts, nil)
    end)
  end

  defp run_on_worker_host(_issue, _recipient, _opts, _remote),
    do: {:error, :remote_lifecycle_boundary_unqualified}

  defp run_on_worker_host_bound(issue, codex_update_recipient, opts, worker_host) do
    Logger.info(
      "Starting worker attempt for #{issue_context(issue)} worker_host=#{worker_host_for_log(worker_host)}"
    )

    case Workspace.create_for_issue(issue, worker_host) do
      {:ok, workspace} ->
        send_worker_runtime_info(codex_update_recipient, issue, worker_host, workspace)

        try do
          with :ok <-
                 StartupDiagnostics.observe(
                   :before_run,
                   :completion,
                   StartupDiagnostics.context(issue, Keyword.get(opts, :attempt)),
                   nil,
                   %{},
                   Config.settings!().hooks.timeout_ms,
                   fn -> Workspace.run_before_run_hook(workspace, issue, worker_host) end
                 ) do
            run_codex_turns(workspace, issue, codex_update_recipient, opts, worker_host)
          end
        after
          StartupDiagnostics.observe(
            :after_run,
            :completion,
            StartupDiagnostics.context(issue, Keyword.get(opts, :attempt)),
            nil,
            %{},
            Config.settings!().hooks.timeout_ms,
            fn -> Workspace.run_after_run_hook(workspace, issue, worker_host) end
          )
        end

      {:error, reason} ->
        {:error, reason}
    end
  end

  defp codex_message_handler(recipient, issue) do
    fn message ->
      send_codex_update(recipient, issue, message)
    end
  end

  defp send_codex_update(recipient, %Issue{id: issue_id}, message)
       when is_binary(issue_id) and is_pid(recipient) do
    send(recipient, {:codex_worker_update, issue_id, message})
    :ok
  end

  defp send_codex_update(_recipient, _issue, _message), do: :ok

  defp send_worker_runtime_info(recipient, %Issue{id: issue_id}, worker_host, workspace)
       when is_binary(issue_id) and is_pid(recipient) and is_binary(workspace) do
    send(
      recipient,
      {:worker_runtime_info, issue_id,
       %{
         worker_host: worker_host,
         workspace_path: workspace
       }}
    )

    :ok
  end

  defp send_worker_runtime_info(_recipient, _issue, _worker_host, _workspace), do: :ok

  defp run_codex_turns(workspace, issue, codex_update_recipient, opts, worker_host) do
    max_turns = Keyword.get(opts, :max_turns, Config.settings!().agent.max_turns)
    issue_state_fetcher = Keyword.get(opts, :issue_state_fetcher, &Tracker.fetch_issues_by_ids/1)

    with {:ok, session} <-
           AppServer.start_session(workspace,
             worker_host: worker_host,
             issue: issue,
             attempt: Keyword.get(opts, :attempt)
           ) do
      try do
        do_run_codex_turns(
          session,
          workspace,
          issue,
          codex_update_recipient,
          opts,
          issue_state_fetcher,
          1,
          max_turns
        )
      after
        AppServer.stop_session(session)
      end
    end
  end

  defp do_run_codex_turns(
         app_session,
         workspace,
         issue,
         codex_update_recipient,
         opts,
         issue_state_fetcher,
         turn_number,
         max_turns
       ) do
    prompt = SymphonyElixir.CompletionHandoff.selected_prompt(issue,
      build_turn_prompt(issue, opts, turn_number, max_turns))

    with {:ok, turn_session} <-
           AppServer.run_turn(
             app_session,
             prompt,
             issue,
             on_message: codex_message_handler(codex_update_recipient, issue)
           ),
         :ok <- SymphonyElixir.CompletionHandoff.finish_review_session(app_session, turn_session, issue) do
      Logger.info("Completed agent run for #{issue_context(issue)} session_id=#{turn_session[:session_id]} workspace=#{workspace} turn=#{turn_number}/#{max_turns}")

      case continue_with_issue?(issue, issue_state_fetcher) do
        {:continue, refreshed_issue} when turn_number < max_turns ->
          Logger.info("Continuing agent run for #{issue_context(refreshed_issue)} after normal turn completion turn=#{turn_number}/#{max_turns}")

          do_run_codex_turns(
            app_session,
            workspace,
            refreshed_issue,
            codex_update_recipient,
            opts,
            issue_state_fetcher,
            turn_number + 1,
            max_turns
          )

        {:continue, refreshed_issue} ->
          Logger.info("Reached agent.max_turns for #{issue_context(refreshed_issue)} with issue still active; returning control to orchestrator")

          :ok

        {:done, _refreshed_issue} ->
          :ok

        {:deferred, _issue} ->
          # The turn completed; provider cooldown is not a worker failure.
          :ok

        {:error, reason} ->
          {:error, reason}
      end
    end
  end

  defp build_turn_prompt(issue, opts, 1, _max_turns), do: PromptBuilder.build_prompt(issue, opts)

  defp build_turn_prompt(_issue, _opts, turn_number, max_turns) do
    """
    Continuation guidance:

    - The previous Codex turn completed normally, but the tracker work item is still in an active state.
    - This is continuation turn ##{turn_number} of #{max_turns} for the current agent run.
    - Resume from the current workspace and workpad state instead of restarting from scratch.
    - The original task instructions and prior turn context are already present in this thread, so do not restate them before acting.
    - Focus on the remaining ticket work and do not end the turn while the issue stays active unless you are truly blocked.
    """
  end

  defp continue_with_issue?(%Issue{id: issue_id} = issue, issue_state_fetcher)
       when is_binary(issue_id) do
    case issue_state_fetcher.([issue_id]) do
      {:ok, [%Issue{} = refreshed_issue | _]} ->
        if active_issue_state?(refreshed_issue.state) and issue_routable?(refreshed_issue) do
          {:continue, refreshed_issue}
        else
          {:done, refreshed_issue}
        end

      {:ok, []} ->
        {:done, issue}

      {:error, {:linear_api_request, :linear_rate_limit_backoff}} ->
        {:deferred, issue}

      {:error, reason} ->
        {:error, {:issue_state_refresh_failed, reason}}
    end
  end

  defp continue_with_issue?(issue, _issue_state_fetcher), do: {:done, issue}

  defp active_issue_state?(state_name) when is_binary(state_name) do
    normalized_state = normalize_issue_state(state_name)

    Config.settings!().tracker.active_states
    |> Enum.any?(fn active_state -> normalize_issue_state(active_state) == normalized_state end)
  end

  defp active_issue_state?(_state_name), do: false

  defp issue_routable?(%Issue{} = issue) do
    Issue.routable?(issue, Config.settings!().tracker.required_labels)
  end

  defp selected_worker_host(nil, []), do: nil

  defp selected_worker_host(preferred_host, configured_hosts) when is_list(configured_hosts) do
    hosts =
      configured_hosts
      |> Enum.map(&String.trim/1)
      |> Enum.reject(&(&1 == ""))
      |> Enum.uniq()

    case preferred_host do
      host when is_binary(host) and host != "" -> host
      _ when hosts == [] -> nil
      _ -> List.first(hosts)
    end
  end

  defp worker_host_for_log(nil), do: "local"
  defp worker_host_for_log(worker_host), do: worker_host

  defp normalize_issue_state(state_name) when is_binary(state_name) do
    state_name
    |> String.trim()
    |> String.downcase()
  end

  defp issue_context(%Issue{id: issue_id, identifier: identifier}) do
    "issue_id=#{issue_id} issue_identifier=#{identifier}"
  end
end

defmodule SymphonyElixir.ExistingLauncherBackend do
  @moduledoc """
  Existing JobLifecycle backend for selected registered SDK/hook scopes only.
  Uses the existing verified launcher, actual manager plan and user systemd.
  Local empty scopes are not remote settlement or an OS escape-denial claim.
  Unselected routes are outside this receipt; no new dispatcher is created.
  """
  @behaviour SymphonyElixir.JobBackend
  @launcher "/home/user/.local/share/cix/service/primary/codex_compatible.py"

  def startup_check do
    with config when is_map(config) <- Application.get_env(:symphony_elixir, :native_job_backend),
         {:ok, names} <- File.ls(config.registry_root),
         true <- Enum.all?(names, fn name ->
           directory = Path.join(config.registry_root, name)
           if File.dir?(directory) do
             with {:ok, bytes} <- File.read(Path.join(directory, "settled.json")),
                  {:ok, receipt} <- Jason.decode(bytes),
                  true <- receipt["os_reaped"] == true and receipt["unknown_external_effects"] == false do
               true
             else
               _ -> false
             end
           else
             true
           end
         end) do
      :ok
    else
      _ -> {:error, :prior_registered_generation_unsettled}
    end
  rescue
    _ -> {:error, :prior_registered_generation_unsettled}
  end

  def prepare(issue, generation) do
    with config when is_map(config) <- Application.get_env(:symphony_elixir, :native_job_backend),
         resolver when is_atom(resolver) <- config[:plan_resolver],
         {:ok, plan} <- resolver.resolve(issue, generation),
         {:ok, boot} <- File.read("/proc/sys/kernel/random/boot_id"),
         true <- String.trim(boot) == config.boot_id,
         true <- valid_plan?(plan, issue.id, generation),
         {:ok, wrapper} <- File.read(@launcher),
         true <- hash(wrapper) == plan["launcher_sha256"],
         root when is_binary(root) <- config[:registry_root],
         true <- Path.type(root) == :absolute,
         directory = Path.join(root, hash(issue.id <> ":" <> generation)),
         false <- File.exists?(directory),
         :ok <- File.mkdir_p(directory),
         :ok <- File.chmod(directory, 0o700),
         binding = %{directory: directory, generation: generation, issue: issue,
                     plan: plan, config: config, frozen_receiver_binding: plan["frozen_receiver_binding"]},
         :ok <- retain(path(binding, "plan.json"), Jason.encode!(plan)),
         :ok <- retain(path(binding, "admission"), "open\n") do
      {:ok, binding}
    else
      why -> {:error, {:existing_launcher_plan_unbound, why}}
    end
  rescue
    _ -> {:error, :existing_launcher_prepare_unknown}
  end

  def reserve(launch) do
    with :ok <- current(launch.binding),
         {:ok, "open\n"} <- File.read(path(launch.binding, "admission")),
         true <- launch.kind in [:sdk, :hook, :provider],
         :ok <- retain(path(launch.binding, "reserve-" <> launch.id),
                       Jason.encode!(%{"id" => launch.id, "kind" => Atom.to_string(launch.kind)})) do
      :ok
    else
      _ -> {:error, :existing_launch_closed_or_unbound}
    end
  end

  def command(launch, executable, arguments) when launch.kind in [:sdk, :hook] do
    b = launch.binding
    with :ok <- current(b),
         {:ok, "open\n"} <- File.read(path(b, "admission")),
         validator when is_function(validator, 4) <- b.config[:command_validator],
         true <- validator.(launch.kind, executable, arguments, b.plan) === true,
         true <- is_binary(executable) and Path.type(executable) == :absolute,
         true <- is_list(arguments) and Enum.all?([executable | arguments], &safe_argument?/1),
         seconds <- min(900, div(b.plan["expires_epoch_ms"] - System.system_time(:millisecond), 1000) - 5),
         true <- seconds > 0,
         unit <- "cix-job-" <> b.generation <> "-" <> launch.id <> ".scope",
         :ok <- retain(path(b, "unit-" <> launch.id), unit <> "\n") do
      # Gate runs INSIDE the scope. Closing admission wins over delayed launches;
      # flock is released only after actual scope/PID/birth registration.
      {:ok, "/usr/bin/sudo",
       ["-n", "/usr/bin/systemd-run", "--scope", "--quiet", "--expand-environment=no", "--slice=cix-bau139.slice", "--unit=" <> unit,
        "--property=CPUQuota=200%", "--property=MemoryMax=2G",
        "--property=MemorySwapMax=512M", "--property=TasksMax=128",
        "--property=RuntimeMaxSec=" <> Integer.to_string(seconds),
        "--property=TimeoutStopSec=2s", "--property=KillMode=control-group",
        "--", "/bin/bash", "-c", launch_gate(), "cix-launch",
        path(b, "gate"), path(b, "admission"), path(b, "started-" <> launch.id),
        b.config.boot_id, Integer.to_string(b.plan["expires_epoch_ms"]), unit,
        slot_path(b) , executable | arguments]}
    else
      _ -> {:error, :selected_launch_not_current}
    end
  end
  def command(_, _, _), do: {:error, :unsupported_launch_kind}

  def close_launches(b) do
    # Same admission lock as the pre-exec gate; never stop primary/unowned units.
    with :ok <- owned(b),
         {_, 0} <- System.cmd("/usr/bin/flock", ["-x", "-w", "1", path(b, "gate"),
          "/bin/bash", "-c",
          "set -eu; printf 'closed\\n' > \"$1.pending\"; sync -f \"$1.pending\"; mv -- \"$1.pending\" \"$1\"; sync -f \"$(dirname -- \"$1\")\"",
          "cix-close", path(b, "admission")], stderr_to_stdout: true),
         {:ok, units} <- registered_units(b) do
      deadline = System.monotonic_time(:millisecond) + 3_000
      result = Enum.reduce_while(units, :ok, fn {id, unit}, _ ->
        _ = System.cmd("/usr/bin/sudo", ["-n", "/usr/bin/systemctl", "--no-block", "stop", unit], stderr_to_stdout: true)
        if await_stopped(b, id, unit, deadline), do: {:cont, :ok}, else: {:halt, {:error, :owned_scope_stop_unconfirmed}}
      end)
      if result == :ok do
        receipt = %{"generation" => b.generation, "boot_id" => b.config.boot_id,
          "units" => Enum.sort(Enum.map(units, &elem(&1, 1))), "admission_closed" => true,
          "scope" => "registered_local_units_only"}
        retain_equal(path(b, "closed-receiving"), Jason.encode!(receipt))
      else
        result
      end
    else
      _ -> {:error, :owned_launch_admission_close_unconfirmed}
    end
  rescue
    _ -> {:error, :owned_scope_close_unknown}
  end

  def collect(context, launches) do
    b = context.binding
    with :ok <- owned(b),
         {:ok, "closed\n"} <- File.read(path(b, "admission")),
         {:ok, names} <- File.ls(b.directory),
         reserved <- names |> Enum.filter(&String.starts_with?(&1, prefix(b) <> "reserve-"))
                           |> Enum.map(&String.replace_prefix(&1, prefix(b) <> "reserve-", "")),
         true <- MapSet.new(reserved) == MapSet.new(Map.keys(launches)),
         {:ok, units} <- registered_units(b),
         expected_local <- for({id, item} <- launches, item.kind in [:sdk, :hook] and item.status != :pending, do: id),
         true <- MapSet.new(Enum.map(units, &elem(&1, 0))) == MapSet.new(expected_local),
         true <- Enum.all?(units, fn {id, unit} -> stopped_registered?(b, id, unit) end),
         true <- Enum.all?(launches, fn {id, item} ->
           item.kind != :provider or remote_settled?(b, id)
         end) do
      proof = %{"generation" => context.generation, "boot_id" => b.config.boot_id,
        "os_reaped" => true, "complete_local_registry" => true,
        "unknown_external_effects" => false,
        "closure_scope" => "selected_registered_sdk_hooks_and_explicit_provider_dispositions",
        "owned_units" => Enum.map(units, &elem(&1, 1)),
        "os_escape_denial_asserted" => false}
      case retain(path(b, "settled.json"), Jason.encode!(proof)) do
        :ok -> {:ok, proof}
        {:error, :eexist} ->
          if File.read(path(b, "settled.json")) == {:ok, Jason.encode!(proof)}, do: {:ok, proof}, else: {:error, :settled_receipt_changed}
        why -> {:error, {:settled_receipt_unconfirmed, why}}
      end
    else
      _ -> {:error, :selected_scope_or_remote_settlement_unconfirmed}
    end
  rescue
    _ -> {:error, :selected_collection_unknown}
  end

  def remote_intent(launch, tool, arguments) do
    with :ok <- current(launch.binding),
         {:ok, "open\n"} <- File.read(path(launch.binding, "admission")) do
      retain(path(launch.binding, "remote-" <> launch.id <> ".intent"),
        Jason.encode!(%{"generation" => launch.generation, "tool" => tool,
                       "arguments_sha256" => hash(:erlang.term_to_binary(arguments))}))
    else
      _ -> {:error, :remote_admission_closed}
    end
  end

  def remote_result(launch, result) do
    b = launch.binding
    # Resolver is supplied by the actual owner, using actual MCP response or
    # authoritative PR readback. A payload success flag is never this receipt.
    with resolver when is_atom(resolver) <- b.config[:remote_disposition],
         {:resolved, receipt} when is_map(receipt) <- resolver.reconcile(launch, result),
         true <- receipt["generation"] == launch.generation and receipt["launch_id"] == launch.id,
         true <- receipt["outcome"] == "RESOLVED" and hex64?(receipt["receiving_sha256"]),
         {:ok, _} <- File.read(path(b, "remote-" <> launch.id <> ".intent")),
         :ok <- retain(path(b, "remote-" <> launch.id <> ".resolved"), Jason.encode!(receipt)) do
      :ok
    else
      _ -> {:error, :remote_outcome_unknown_readback_only}
    end
  rescue
    _ -> {:error, :remote_outcome_unknown_readback_only}
  end

  @doc "Current retained job reservation after registered producer scopes closed."
  def resource_current?(binding, plan) when is_map(binding) and is_map(plan) do
    with :ok <- owned(binding),
         true <- SymphonyElixir.ExistingLauncherBinding.phase_current?(binding, plan),
         {:ok, "closed\n"} <- File.read(path(binding, "admission")),
         {:ok, close_bytes} <- File.read(path(binding, "closed-receiving")),
         {:ok, close} <- Jason.decode(close_bytes),
         {:ok, settle_bytes} <- File.read(path(binding, "settled.json")),
         {:ok, settled} <- Jason.decode(settle_bytes),
         {:ok, units} <- registered_units(binding),
         names = Enum.sort(Enum.map(units, &elem(&1, 1))),
         true <- close["generation"] == binding.generation and close["boot_id"] == binding.config.boot_id,
         true <- close["scope"] == "registered_local_units_only",
         true <- close["admission_closed"] == true and Enum.sort(close["units"]) == names,
         true <- settled["generation"] == binding.generation and settled["boot_id"] == binding.config.boot_id,
         true <- settled["closure_scope"] == "selected_registered_sdk_hooks_and_explicit_provider_dispositions",
         true <- settled["os_reaped"] == true and settled["complete_local_registry"] == true,
         true <- settled["unknown_external_effects"] == false and Enum.sort(settled["owned_units"]) == names,
         true <- plan["cpu_max"] == "200000 100000" and plan["memory_max"] == "2147483648" and
                 plan["swap_max"] == "536870912" and plan["pids_max"] == "128",
         true <- Enum.all?(units, fn {id, unit} -> stopped_registered?(binding, id, unit) end) do
      # The actual started marker is emitted by the existing inside-scope gate
      # only after checking these registered kernel caps. Re-check actual empty
      # receiving; an absent cgroup is not required to remain a live leaf.
      true
    else
      _ -> false
    end
  rescue
    _ -> false
  end
  def resource_current?(_, _), do: false

  defp owned(b) do
    with {:ok, boot} <- File.read("/proc/sys/kernel/random/boot_id"),
         true <- String.trim(boot) == b.config.boot_id,
         {:ok, bytes} <- File.read(path(b, "plan.json")),
         true <- bytes == Jason.encode!(b.plan) do
      :ok
    else
      _ -> {:error, :owned_generation_binding_changed}
    end
  end

  defp current(b) do
    with {:ok, boot} <- File.read("/proc/sys/kernel/random/boot_id"),
         true <- String.trim(boot) == b.config.boot_id,
         true <- System.system_time(:millisecond) < b.plan["expires_epoch_ms"],
         {:ok, actual} <- b.config.plan_resolver.resolve(b.issue, b.generation),
         true <- actual == b.plan,
         {:ok, bytes} <- File.read(path(b, "plan.json")),
         true <- bytes == Jason.encode!(b.plan) do
      :ok
    else
      _ -> {:error, :actual_plan_boot_or_expiry_changed}
    end
  end

  defp valid_plan?(p, issue, generation) when is_map(p) do
    p["issue_id"] == issue and p["generation"] == generation and
      Enum.all?(~w(claim_id actor_id allocation_id phase_id), &(is_binary(p[&1]) and p[&1] != "")) and
      is_integer(p["expires_epoch_ms"]) and p["expires_epoch_ms"] > System.system_time(:millisecond) and
      p["cpu_max"] == "200000 100000" and p["memory_max"] == "2147483648" and
      p["swap_max"] == "536870912" and p["pids_max"] == "128" and
      is_map(p["frozen_receiver_binding"]) and hex64?(p["launcher_sha256"])
  end
  defp valid_plan?(_, _, _), do: false
  defp safe_argument?(x), do: is_binary(x) and not String.contains?(x, <<0>>)
  defp hex64?(x), do: is_binary(x) and Regex.match?(~r/\A[0-9a-f]{64}\z/, x)
  defp hash(x), do: :crypto.hash(:sha256, x) |> Base.encode16(case: :lower)
  defp prefix(_b), do: ""
  defp path(b, suffix), do: Path.join(b.directory, prefix(b) <> suffix)

  defp registered_units(b) do
    with {:ok, names} <- File.ls(b.directory) do
      Enum.reduce_while(Enum.filter(names, &String.starts_with?(&1, prefix(b) <> "unit-")), {:ok, []}, fn name, {:ok, acc} ->
        id = String.replace_prefix(name, prefix(b) <> "unit-", "")
        unit = "cix-job-" <> b.generation <> "-" <> id <> ".scope"
        if File.read(Path.join(b.directory, name)) == {:ok, unit <> "\n"},
          do: {:cont, {:ok, [{id, unit} | acc]}}, else: {:halt, {:error, :unit_identity_changed}}
      end)
    end
  end
  defp await_stopped(b, id, unit, deadline) do
    cond do
      stopped_registered?(b, id, unit) -> true
      System.monotonic_time(:millisecond) >= deadline -> false
      true -> Process.sleep(20); await_stopped(b, id, unit, deadline)
    end
  end
  defp terminal?(unit) do
    {state, status} = System.cmd("/usr/bin/systemctl", ["show", unit, "--property=ActiveState", "--value"], stderr_to_stdout: true)
    status == 0 and String.trim(state) in ["inactive", "failed"]
  end
  defp stopped_registered?(b, id, unit) do
    with {:ok, marker} <- File.read(path(b, "started-" <> id)),
         [pid, birth, boot, cg] <- String.split(marker, "\n", trim: true),
         true <- boot == b.config.boot_id and String.ends_with?(cg, "/" <> unit),
         true <- terminal?(unit),
         true <- empty_cgroup?(cg),
         true <- birth_gone?(pid, birth) do
      true
    else
      _ -> false
    end
  end
  defp empty_cgroup?(cg) do
    case File.read("/sys/fs/cgroup" <> cg <> "/cgroup.events") do
      {:ok, events} -> "populated 0" in String.split(events, "\n", trim: true)
      {:error, :enoent} -> true
      _ -> false
    end
  end
  defp birth_gone?(pid, birth) do
    case File.read("/proc/" <> pid <> "/stat") do
      {:error, :enoent} -> true
      {:ok, stat} ->
        [_comm, tail] = String.split(stat, ")", parts: 2)
        Enum.at(String.split(tail), 19) != birth
      _ -> false
    end
  end
  defp remote_settled?(b, id) do
    case File.read(path(b, "remote-" <> id <> ".intent")) do
      {:error, :enoent} -> true
      {:ok, _} ->
        case File.read(path(b, "remote-" <> id <> ".resolved")) do
          {:ok, bytes} ->
            case Jason.decode(bytes) do
              {:ok, r} -> r["generation"] == b.generation and r["launch_id"] == id and r["outcome"] == "RESOLVED" and hex64?(r["receiving_sha256"])
              _ -> false
            end
          _ -> false
        end
      _ -> false
    end
  end
  defp retain_equal(file, bytes) do
    case retain(file, bytes) do
      :ok -> :ok
      {:error, :eexist} -> if File.read(file) == {:ok, bytes}, do: :ok, else: {:error, :receipt_changed}
      error -> error
    end
  end
  defp retain(file, bytes) do
    case File.open(file, [:write, :binary, :exclusive]) do
      {:ok, io} ->
        result = with :ok <- IO.binwrite(io, bytes), :ok <- :file.sync(io), do: :ok
        closed = File.close(io)
        if result == :ok and closed == :ok, do: :ok, else: {:error, :receipt_sync_unknown}
      why -> why
    end
  end
  defp slot_path(b) do
    number = if b.plan["issue_id"] == "73eaf815-7a67-4d60-8ebf-5b6545f75d16", do: "1", else: "0"
    "/home/user/src/cix-c141-completion-prep-20261014-v1/locks/slot" <> number
  end

  defp launch_gate do
    """
    set -eu
    gate=$1; admission=$2; marker=$3; boot=$4; expires=$5; unit=$6; slot=$7; shift 7
    exec 9>"$gate"
    flock -x -w 5 9
    test "$(cat "$admission")" = open
    test "$(cat /proc/sys/kernel/random/boot_id)" = "$boot"
    test "$(date +%s%3N)" -lt "$expires"
    cg=$(awk -F: '$1=="0" {print $3}' /proc/self/cgroup)
    test "${cg##*/}" = "$unit"
    test "$(cat "/sys/fs/cgroup$cg/cpu.max")" = "200000 100000"
    test "$(cat "/sys/fs/cgroup$cg/memory.max")" = 2147483648
    test "$(cat "/sys/fs/cgroup$cg/memory.swap.max")" = 536870912
    test "$(cat "/sys/fs/cgroup$cg/pids.max")" = 128
    birth=$(awk '{print $22}' "/proc/$$/stat")
    printf '%s\\n' "$$" "$birth" "$boot" "$cg" > "$marker.pending"
    sync -f "$marker.pending"
    mv -- "$marker.pending" "$marker"
    sync -f "$(dirname -- "$marker")"
    flock -u 9
    exec 9>&-
    exec /usr/bin/flock -n "$slot" /usr/bin/setpriv --reuid=1000 --regid=1000 --init-groups /usr/bin/env HOME=/home/user USER=user LOGNAME=user "$@"
    """
  end
end

defmodule SymphonyElixir.ExistingLauncherBinding do
  @moduledoc "Selected existing command and actual provider receiving bindings; no defaults."
  alias SymphonyElixir.Config
  @launcher "/home/user/.local/share/cix/service/primary/codex_compatible.py"
  @sdk "/usr/bin/python3 -I /home/user/.local/share/cix/service/primary/codex_compatible.py app-server"

  def command_validator(kind, executable, ["-lc", command], plan)
      when kind in [:sdk, :hook] and is_binary(command) and is_map(plan) do
    with true <- executable in Enum.reject([System.find_executable("bash"),
                         System.find_executable("sh"), "/bin/sh"], &is_nil/1),
         true <- pinned_executable?(executable, plan),
         {:ok, wrapper} <- File.read(@launcher),
         true <- digest(wrapper) == plan["launcher_sha256"] do
      settings = Config.settings!()
      case kind do
        :sdk ->
          executable in Enum.reject([System.find_executable("bash"), "/bin/sh"], &is_nil/1) and
            settings.codex.command == @sdk and pinned_executable?("/usr/bin/python3", plan) and
            sdk_command?(command)
        :hook ->
          hooks = settings.hooks
          Enum.any?([:after_create, :before_run, :after_run, :before_remove], fn key ->
            configured = Map.get(hooks, key)
            is_binary(configured) and configured != "" and command == configured
          end) and executable == System.find_executable("sh")
      end
    else
      _ -> false
    end
  rescue
    _ -> false
  end
  def command_validator(_, _, _, _), do: false
  # Existing runtime loader names this capture command_valid?/4.
  def command_valid?(kind, executable, arguments, plan),
    do: command_validator(kind, executable, arguments, plan)

  def phase_current?(binding, plan) do
    with true <- binding.plan == plan,
         {:ok, current} <- SymphonyElixir.ExistingLauncherPlan.current_issued_template(binding.config, binding.issue),
         true <- Enum.all?(~w(phase_id allocation_id expires_epoch_ms cpu_max memory_max swap_max pids_max launcher_sha256 executable_sha256),
                            &(Map.has_key?(plan, &1) and current[&1] == plan[&1])),
         true <- System.system_time(:millisecond) < plan["expires_epoch_ms"] do
      true
    else
      _ -> false
    end
  rescue
    _ -> false
  end

  def reconcile(launch, result) do
    config = launch.binding.config
    # Getter belongs to the actual AppServer owned-port response/receiving edge;
    # it must return the observed request/correlation/provenance, not JSON flags.
    with getter when is_function(getter, 2) <- config[:provider_receiving_getter],
         {:ok, receipt} when is_map(receipt) <- getter.(launch, result),
         true <- receipt["generation"] == launch.generation and receipt["launch_id"] == launch.id,
         true <- receipt["server"] == "codex_apps",
         true <- receipt["tool"] in ["github.get_pr_info", "github.merge_pull_request"],
         true <- present?(receipt["thread_id"]) and present?(receipt["request_id"]),
         true <- receipt["request_result_sha256"] == digest(Jason.encode!(result)),
         true <- receipt["outcome"] == "RESOLVED" and hex?(receipt["receiving_sha256"]),
         true <- known_receiving?(receipt, result) do
      {:resolved, receipt}
    else
      _ -> {:error, :owned_provider_disposition_unknown_readback_only}
    end
  rescue
    _ -> {:error, :owned_provider_disposition_unknown_readback_only}
  end

  defp known_receiving?(%{"receiving_kind" => "authoritative_readback"} = r, _),
    do: hex?(r["readback_receiving_sha256"]) and present?(r["readback_request_id"])
  defp known_receiving?(%{"receiving_kind" => "direct_response"}, result) when is_map(result),
    do: result["provider_outcome"] != "UNKNOWN" and Map.has_key?(result, "provider_result")
  defp known_receiving?(_, _), do: false

  defp sdk_command?(command) do
    case String.split(command, " && ", parts: 2) do
      ["exec " <> configured] -> configured == @sdk
      ["unset " <> names, "exec " <> configured] ->
        tokens = String.split(names, " ", trim: true)
        configured == @sdk and tokens != [] and Enum.join(tokens, " ") == names and
          Enum.all?(tokens, &Regex.match?(~r/\A[A-Za-z_][A-Za-z0-9_]*\z/, &1))
      _ -> false
    end
  end
  defp pinned_executable?(path, plan) do
    with pins when is_map(pins) <- plan["executable_sha256"],
         expected when is_binary(expected) <- pins[path],
         true <- hex?(expected),
         {:ok, bytes} <- File.read(path) do
      digest(bytes) == expected
    else
      _ -> false
    end
  end
  defp present?(x), do: is_binary(x) and String.trim(x) != ""
  defp hex?(x), do: is_binary(x) and Regex.match?(~r/\A[0-9a-f]{64}\z/, x)
  defp digest(x), do: :crypto.hash(:sha256, x) |> Base.encode16(case: :lower)
end
