defmodule SymphonyElixir.JobLifecycle do
  @moduledoc """
  Native local launch-generation registry. This process stays in the manager
  cgroup, never in a worker leaf. No absent binding or scoped reap is success.
  A qualified backend and pinned resource/receiver plan are mandatory.
  """
  use GenServer
  @context_key {__MODULE__, :context}

  def start_link(opts), do: GenServer.start_link(__MODULE__, opts, name: __MODULE__)
  def init(opts) do
    backend = Keyword.fetch!(opts, :backend)
    Code.ensure_loaded(backend)
    recovery = if function_exported?(backend, :startup_check, 0), do: backend.startup_check(), else: :ok
    {:ok, %{backend: backend, recovery: recovery, jobs: %{}}}
  end

  def open(issue) do
    case Process.whereis(__MODULE__) do
      nil -> {:error, :job_lifecycle_backend_not_installed}
      _ -> GenServer.call(__MODULE__, {:open, issue}, 35_000)
    end
  end

  @spec registered_sdk_port?(map(), port(), pid()) :: boolean()
  def registered_sdk_port?(%{generation: gen}, port, owner),
    do: GenServer.call(__MODULE__, {:registered_sdk_port, gen, port, owner})

  def handle_call({:registered_sdk_port, gen, port, owner}, _from, state) do
    case state.jobs[gen] do
      %{owner: ^owner, status: :open, launches: launches} ->
        valid = Port.info(port, :connected) == {:connected, owner} &&
          Enum.any?(launches, fn {_id, launch} -> launch.kind == :sdk && Map.get(launch, :port) == port end)
        {:reply, valid, state}
      _ -> {:reply, false, state}
    end
  end

  def context, do: Process.get(@context_key)
  def with_context(context, fun) do
    previous = context()
    Process.put(@context_key, context)
    try do: fun.(), after: Process.put(@context_key, previous)
  end

  def within_worker(issue, recipient, fun) do
    with {:ok, context} <- open(issue) do
      if is_pid(recipient), do: send(recipient, {:worker_runtime_info, issue.id, %{job_context: context}})
      with_context(context, fn ->
        try do: fun.(), after: close(context)
      end)
    end
  end

  def close(%{generation: gen}), do: GenServer.call(__MODULE__, {:close, gen})
  def collect(%{generation: gen}), do: GenServer.call(__MODULE__, {:collect, gen})
  def collect(_), do: {:error, :producer_generation_unbound}

  def system_cmd(executable, args, opts) do
    with {:ok, launch} <- reserve(context(), :hook),
         {:ok, command, arguments} <- backend_command(launch, executable, args) do
      try do
        System.cmd(command, arguments, opts)
      after
        finish(launch)
      end
    else
      {:error, why} -> raise "Owned hook launch held: #{inspect(why)}"
    end
  end

  def open_port({:spawn_executable, executable}, opts) do
    with {:ok, launch} <- reserve(context(), :sdk),
         {:ok, command, args} <- backend_command(launch, List.to_string(executable),
                                                Enum.map(port_option(opts, :args, []), &to_string/1)) do
      try do
        port = Port.open({:spawn_executable, String.to_charlist(command)},
                         replace_port_option(opts, :args, Enum.map(args, &String.to_charlist/1)))
        :ok = GenServer.call(__MODULE__, {:port, launch.generation, launch.id, port})
        port
      rescue
        error -> finish(launch); reraise error, __STACKTRACE__
      end
    else
      {:error, why} -> raise "Owned SDK launch held: #{inspect(why)}"
    end
  end

  def remote_call(tool, arguments, fun) do
    with {:ok, launch} <- reserve(context(), :provider),
         :ok <- GenServer.call(__MODULE__, {:remote_intent, launch, tool, arguments}, 35_000) do
      try do
        result = fun.()
        GenServer.call(__MODULE__, {:remote_result, launch, result})
        result
      catch
        kind, reason ->
          GenServer.call(__MODULE__, {:remote_unknown, launch})
          :erlang.raise(kind, reason, __STACKTRACE__)
      after
        finish(launch)
      end
    else
      {:error, why} -> %{"success" => false, "output" => "Provider held: #{inspect(why)}"}
    end
  end


  @doc "Register a response observed by the actual owner on its registered SDK port."
  @spec provider_observation(String.t(), String.t(), map(), port(), String.t(), map()) :: :ok | {:error, term()}
  def provider_observation(tool, request_id, result, port, thread_id, details \\ %{}) do
    case context() do
      %{generation: gen} ->
        GenServer.call(__MODULE__, {:provider_observation, gen, tool, request_id, result, port, thread_id, details})
      _ -> {:error, :provider_generation_unbound}
    end
  end

  @doc "Read the actual response receipt inside the backend disposition call."
  @spec provider_receiving(map(), map()) :: {:ok, map()} | {:error, term()}
  def provider_receiving(launch, result) do
    case Process.get({__MODULE__, :provider_receiving}) do
      %{"generation" => gen, "launch_id" => id, "request_result_sha256" => sha} = receipt
          when gen == launch.generation and id == launch.id ->
        if sha == response_hash(result), do: {:ok, receipt}, else: {:error, :provider_response_changed}
      _ -> {:error, :actual_provider_receipt_not_bound}
    end
  end

  def handle_call({:provider_observation, gen, tool, request_id, result, port, thread_id, details},
                  {owner, _}, state) do
    reply =
      with %{owner: ^owner, status: :open, launches: launches} <- state.jobs[gen],
           {:connected, ^owner} <- Port.info(port, :connected),
           true <- Enum.any?(launches, fn {_id, launch} -> launch.kind == :sdk && Map.get(launch, :port) == port end),
           [{id, _}] <- Enum.filter(launches, fn {_id, launch} ->
             launch.kind == :provider && launch.status == :effect_pending && Map.get(launch, :tool) == tool
           end),
           true <- is_binary(request_id) && request_id != "" && is_binary(thread_id) && thread_id != "",
           true <- tool in ["github.get_pr_info", "github.merge_pull_request"],
           true <- is_map(result) && Map.has_key?(result, "provider_result") &&
                   result["provider_outcome"] != "UNKNOWN" do
        packet = %{"generation" => gen, "launch_id" => id, "server" => "codex_apps",
          "tool" => tool, "request_id" => request_id, "thread_id" => thread_id,
          "request_result_sha256" => response_hash(result), "outcome" => "RESOLVED",
          "receiving_kind" => Map.get(details, "receiving_kind", "direct_response"),
          "owner_pid" => inspect(owner), "registered_port" => inspect(port),
          "observed_unix_ms" => System.system_time(:millisecond)}
        packet = Map.merge(packet, Map.take(details, ~w(readback_request_id readback_receiving_sha256)))
        receipt = Map.put(packet, "receiving_sha256", response_hash(packet))
        {:ok, id, receipt}
      else
        _ -> {:error, :owned_provider_observation_unconfirmed}
      end
    case reply do
      {:ok, id, receipt} ->
        {:reply, :ok, put_in(state, [:jobs, gen, :launches, id, :actual_receiving], receipt)}
      error -> {:reply, error, state}
    end
  end

  defp response_hash(value), do: :crypto.hash(:sha256, Jason.encode!(value)) |> Base.encode16(case: :lower)

  defp backend_remote_result(state, launch, result) do
    receipt = get_in(state, [:jobs, launch.generation, :launches, launch.id, :actual_receiving])
    previous = Process.put({__MODULE__, :provider_receiving}, receipt)
    try do
      state.backend.remote_result(launch, result)
    after
      if is_nil(previous), do: Process.delete({__MODULE__, :provider_receiving}),
                           else: Process.put({__MODULE__, :provider_receiving}, previous)
    end
  end

  defp reserve(%{generation: gen}, kind), do: GenServer.call(__MODULE__, {:reserve, gen, kind}, 35_000)
  defp reserve(_, _), do: {:error, :launch_generation_unbound}
  defp finish(launch), do: GenServer.call(__MODULE__, {:finish, launch.generation, launch.id})
  defp backend_command(launch, exe, args), do: GenServer.call(__MODULE__, {:command, launch, exe, args}, 35_000)

  def handle_call({:open, _issue}, _from, %{recovery: recovery} = state) when recovery != :ok,
    do: {:reply, {:error, {:native_startup_reconciliation_required, recovery}}, state}
  def handle_call({:open, issue}, {owner, _}, state) do
    generation = Base.encode16(:crypto.strong_rand_bytes(16), case: :lower)
    case state.backend.prepare(Map.put(issue, :native_owner_pid, owner), generation) do
      {:ok, binding} ->
        context = %{issue_id: issue.id, generation: generation, binding: binding, frozen_receiver_binding: Map.get(binding, :frozen_receiver_binding)}
        monitor = Process.monitor(owner)
        job = %{context: context, status: :open, launches: %{}, remote_unknown: false, owner: owner, monitor: monitor}
        case get_in(binding, [:plan, "expires_epoch_ms"]) do
          expires when is_integer(expires) -> Process.send_after(self(), {:expire_generation, generation}, max(0, expires - System.system_time(:millisecond)))
          _ -> :ok
        end
        {:reply, {:ok, context}, put_in(state, [:jobs, generation], job)}
      {:error, _} = error -> {:reply, error, state}
    end
  end

  def handle_call({:reserve, gen, kind}, _from, state) do
    case state.jobs[gen] do
      %{status: :open} = job ->
        id = Base.encode16(:crypto.strong_rand_bytes(16), case: :lower)
        launch = %{id: id, generation: gen, kind: kind, binding: job.context.binding}
        case state.backend.reserve(launch) do
          :ok -> {:reply, {:ok, launch}, put_in(state, [:jobs, gen, :launches, id], %{kind: kind, status: :pending})}
          {:error, _} = error -> {:reply, error, state}
        end
      _ -> {:reply, {:error, :generation_closed_or_unknown}, state}
    end
  end

  def handle_call({:command, launch, exe, args}, _from, state) do
    case Map.get(state.jobs, launch.generation) do
      %{status: :open, context: context, launches: launches} ->
        case Map.get(launches, launch.id) do
          %{status: :pending, kind: kind} when kind in [:hook, :sdk] ->
            if launch.kind == kind and launch.binding == context.binding do
              result = state.backend.command(launch, exe, args)
              next = if match?({:ok, _, _}, result), do: put_in(state, [:jobs, launch.generation, :launches, launch.id, :status], :authorized), else: state
              {:reply, result, next}
            else
              {:reply, {:error, :launch_binding_changed}, state}
            end
          _ -> {:reply, {:error, :launch_unregistered_or_already_authorized}, state}
        end
      _ -> {:reply, {:error, :generation_closed_or_unknown}, state}
    end
  end
  def handle_call({:port, gen, id, port}, _from, state) do
    case {get_in(state, [:jobs, gen, :status]), get_in(state, [:jobs, gen, :launches, id])} do
      {:open, %{status: :authorized, kind: :sdk}} -> {:reply, :ok, put_in(state, [:jobs, gen, :launches, id, :port], port)}
      _ -> if Port.info(port), do: Port.close(port)
           {:reply, {:error, :port_registration_closed_or_changed}, state}
    end
  end
  def handle_call({:finish, gen, id}, _from, state) do
    if get_in(state, [:jobs, gen, :launches, id]),
      do: {:reply, :ok, put_in(state, [:jobs, gen, :launches, id, :status], :returned)},
      else: {:reply, {:error, :launch_unknown}, state}
  end
  def handle_call({:close, gen}, _from, state) do
    case state.jobs[gen] do
      nil -> {:reply, {:error, :generation_unknown}, state}
      %{status: :closed} = job -> {:reply, Map.get(job, :close_result, {:error, :close_unconfirmed}), state}
      job ->
        # Close admission first and retain CLOSED/HOLD on EVERY failure path.
        closed = put_in(state, [:jobs, gen, :status], :closed)
        result = safe_backend_close(state.backend, job.context.binding)
        {:reply, result, put_in(closed, [:jobs, gen, :close_result], result)}
    end
  end
  def handle_call({:collect, gen}, _from, state) do
    job = state.jobs[gen]
    result =
      if job && job.status == :closed && Map.get(job, :close_result) == :ok && !job.remote_unknown && !Enum.any?(job.launches, fn {_id, launch} -> launch.kind == :provider && launch.status == :effect_pending end) do
        state.backend.collect(job.context, job.launches)
      else
        {:error, :launches_or_effects_not_closed}
      end
    {:reply, result, state}
  end
  def handle_call({:remote_intent, launch, tool, arguments}, _from, state) do
    case state.jobs[launch.generation] do
      %{status: :open, context: context, launches: launches} ->
        case launches[launch.id] do
          %{kind: :provider, status: :pending} when launch.binding == context.binding ->
            result = state.backend.remote_intent(launch, tool, arguments)
            next = if result == :ok, do: update_in(state, [:jobs, launch.generation, :launches, launch.id], &Map.merge(&1, %{status: :effect_pending, tool: tool, arguments: arguments})), else: state
            {:reply, result, next}
          _ -> {:reply, {:error, :remote_launch_unregistered_or_reused}, state}
        end
      _ -> {:reply, {:error, :remote_generation_closed}, state}
    end
  end
  def handle_call({:remote_result, %{generation: gen}, _result}, _from, state) when not is_map_key(state.jobs, gen),
    do: {:reply, {:error, :remote_generation_unknown}, state}
  def handle_call({:remote_unknown, %{generation: gen}}, _from, state) when not is_map_key(state.jobs, gen),
    do: {:reply, {:error, :remote_generation_unknown}, state}
  def handle_call({:remote_result, launch, result}, _from, state) do
    disposition =
      case get_in(state, [:jobs, launch.generation, :launches, launch.id]) do
        %{kind: :provider, status: :effect_pending} -> backend_remote_result(state, launch, result)
        _ -> {:error, :remote_result_unregistered_or_reused}
      end
    unknown = disposition != :ok
    next = update_in(state, [:jobs, launch.generation, :remote_unknown], &(&1 || unknown))
    next = if disposition == :ok, do: put_in(next, [:jobs, launch.generation, :launches, launch.id, :status], :resolved), else: next
    {:reply, disposition, next}
  end
  def handle_call({:remote_unknown, launch}, _from, state),
    do: {:reply, :ok, put_in(state, [:jobs, launch.generation, :remote_unknown], true)}
  # The manager monitor closes the physical gate even when Task.after cannot run.
  def handle_info({:DOWN, ref, :process, owner, _reason}, state) do
    case Enum.find(state.jobs, fn {_gen, job} -> job.monitor == ref && job.owner == owner end) do
      {gen, _} -> {:noreply, close_abnormal(state, gen)}
      nil -> {:noreply, state}
    end
  end
  def handle_info({:expire_generation, gen}, state), do: {:noreply, close_abnormal(state, gen)}
  defp close_abnormal(state, gen) do
    case state.jobs[gen] do
      %{status: :open} = job ->
        closed = put_in(state, [:jobs, gen, :status], :closed)
        result = safe_backend_close(state.backend, job.context.binding)
        put_in(closed, [:jobs, gen, :close_result], result)
      _ -> state
    end
  end
  defp safe_backend_close(backend, binding) do
    backend.close_launches(binding)
  rescue
    _ -> {:error, :backend_close_exception_unconfirmed}
  catch
    _kind, _reason -> {:error, :backend_close_exit_unconfirmed}
  end
  defp port_option(options, key, default) do
    case Enum.find(options, fn
      {^key, _value} -> true
      _ -> false
    end) do
      {^key, value} -> value
      nil -> default
    end
  end
  defp replace_port_option(options, key, value), do: Enum.reject(options, fn
    {^key, _} -> true
    _ -> false
  end) ++ [{key, value}]

end
