defmodule SymphonyElixir do
  @moduledoc """
  Entry point for the Symphony orchestrator.
  """

  @doc """
  Start the agent runtime in the current BEAM node.
  """
  @spec start_link() :: Supervisor.on_start()
  def start_link do
    SymphonyElixir.AgentRuntimeSupervisor.start_link([])
  end
end

defmodule SymphonyElixir.Application do
  @moduledoc """
  OTP application entrypoint that starts core supervisors and workers.
  """

  use Application

  @dialyzer {:nowarn_function, start_burrito_cli: 0}

  @impl true
  def start(_type, _args) do
    if burrito_runtime?() do
      start_burrito_cli()
    else
      start_runtime()
    end
  end

  @doc false
  @spec start_runtime() :: Supervisor.on_start()
  def start_runtime do
    :ok = SymphonyElixir.SelectedCompletionRuntime.load()
    :ok = SymphonyElixir.LogFile.configure()

    children = [
      {Phoenix.PubSub, name: SymphonyElixir.PubSub},
      SymphonyElixir.WorkflowStore,
      SymphonyElixir.Linear.RequestGate,
      SymphonyElixir.AgentRuntimeSupervisor,
      SymphonyElixir.HttpServer,
      SymphonyElixir.StatusDashboard
    ]

    children =
      case Application.get_env(:symphony_elixir, :native_job_backend) do
        config when is_map(config) ->
          List.insert_at(children, 3, {SymphonyElixir.JobLifecycle,
            backend: Map.get(config, :backend, SymphonyElixir.NativeJobBackend)})
        _ -> children
      end

    Supervisor.start_link(
      children,
      strategy: :one_for_one,
      name: SymphonyElixir.Supervisor
    )
  end

  @impl true
  def stop(_state) do
    SymphonyElixir.StatusDashboard.render_offline_status()
    :ok
  end

  defp start_burrito_cli do
    Task.start_link(fn ->
      SymphonyElixir.CLI.main(
        plain_arguments(),
        &start_runtime/0
      )
    end)
  end

  defp burrito_runtime?, do: System.get_env("__BURRITO") == "1"

  defp plain_arguments, do: Enum.map(:init.get_plain_arguments(), &to_string/1)
end

defmodule SymphonyElixir.SelectedCompletionRuntime do
  @moduledoc "Pinned configuration for the existing selected launcher and handoff."
  import Bitwise

  @spec load() :: :ok | {:error, term()}
  def load do
    case {System.get_env("CIX_COMPLETION_BINDING_PATH"), System.get_env("CIX_COMPLETION_BINDING_SHA256")} do
      {nil, nil} -> :ok
      {path, expected} when is_binary(path) and is_binary(expected) ->
        with true <- Path.type(path) == :absolute &&
                     Regex.match?(~r/\A[0-9a-f]{64}\z/, expected),
             {:ok, stat} <- File.lstat(path),
             true <- stat.type == :regular && (stat.mode &&& 0o022) == 0,
             {:ok, bytes} <- File.read(path),
             true <- digest(bytes) == expected,
             {:ok, data} <- Jason.decode(bytes),
             "cix141-existing-launcher-v1" <- data["mode"],
             {:ok, boot} <- File.read("/proc/sys/kernel/random/boot_id"),
             true <- String.trim(boot) == data["boot_id"],
             {:ok, runtime} <- File.read(data["runtime_path"]),
             true <- digest(runtime) == data["runtime_sha256"],
             true <- Enum.all?(~w(registry_root phase_path phase_sha256 time_amendment_path
                                    time_amendment_sha256 boot_id), &(is_binary(data[&1]) && data[&1] != "")),
             true <- is_map(data["plan_template"]),
             :ok <- File.mkdir_p(data["registry_root"]),
             :ok <- File.chmod(data["registry_root"], 0o700) do
          config = %{registry_root: data["registry_root"], phase_path: data["phase_path"],
            phase_sha256: data["phase_sha256"], time_amendment_path: data["time_amendment_path"],
            time_amendment_sha256: data["time_amendment_sha256"], boot_id: data["boot_id"]}
          config = Map.merge(config, %{backend: SymphonyElixir.ExistingLauncherBackend,
            plan_resolver: SymphonyElixir.ExistingLauncherPlan,
            command_validator: &SymphonyElixir.ExistingLauncherBinding.command_valid?/4,
            remote_disposition: SymphonyElixir.ExistingLauncherBinding,
            provider_receiving_getter: &SymphonyElixir.Codex.AppServer.provider_receiving/2,
            lifecycle_path: data["lifecycle_path"], lifecycle_sha256: data["lifecycle_sha256"],
            lifecycle_python_sha256: data["lifecycle_python_sha256"],
            native_review_command: data["native_review_command"],
            github_server: "codex_apps", plan_template: data["plan_template"]})
          Application.put_env(:symphony_elixir, :native_job_backend, config)
          :ok
        else
          why -> {:error, {:selected_runtime_binding_not_received, why}}
        end
      _ -> {:error, :selected_runtime_binding_pair_missing}
    end
  rescue
    _ -> {:error, :selected_runtime_binding_unreadable}
  end

  defp digest(bytes), do: :crypto.hash(:sha256, bytes) |> Base.encode16(case: :lower)
end
