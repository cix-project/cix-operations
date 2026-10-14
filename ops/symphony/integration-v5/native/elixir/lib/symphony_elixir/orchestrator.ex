defmodule SymphonyElixir.Orchestrator do
  @moduledoc """
  Polls the configured issue tracker and dispatches repository copies to Codex-backed workers.
  """

  use GenServer
  require Logger
  import Bitwise, only: [<<<: 2]

  alias SymphonyElixir.{
    AdmissionPolicy,
    AgentRunner,
    Config,
    FailureIsolation,
    StatusDashboard,
    Tracker,
    Workspace
  }

  alias SymphonyElixir.Tracker.Issue

  @continuation_retry_delay_ms 1_000
  @failure_retry_base_ms 10_000
  # Slightly above the dashboard render interval so "checking now…" can render.
  @poll_transition_render_delay_ms 20
  @empty_codex_totals %{
    input_tokens: 0,
    output_tokens: 0,
    total_tokens: 0,
    seconds_running: 0
  }

  defmodule State do
    @moduledoc """
    Runtime state for the orchestrator polling loop.
    """

    defstruct [
      :poll_interval_ms,
      :max_concurrent_agents,
      :next_poll_due_at_ms,
      :poll_check_in_progress,
      :tick_timer_ref,
      :tick_token,
      task_supervisor: SymphonyElixir.TaskSupervisor,
      running: %{},
      completion_held: %{},
      completed: MapSet.new(),
      claimed: MapSet.new(),
      blocked: %{},
      retry_attempts: %{},
      codex_totals: nil,
      codex_rate_limits: nil
    ]
  end


  @doc "Actual current owner metadata for the existing completion journal."
  def completion_owner_metadata(issue_id, generation) do
    GenServer.call(__MODULE__, {:completion_owner_metadata, issue_id, generation}, 5_000)
  end

  @impl true
  def handle_call({:completion_owner_metadata, issue_id, generation}, _from, state) do
    entry = Map.get(state.running, issue_id) || Map.get(state.completion_held, issue_id) || Map.get(state.blocked, issue_id)
    reply = owner_metadata_from_state(state, issue_id, generation, entry)
    {:reply, reply, state}
  end

  defp owner_metadata_from_state(state, issue_id, generation, entry) do
    with true <- MapSet.member?(state.claimed, issue_id),
         %{job_context: %{generation: ^generation, binding: binding}} <- entry,
         plan when is_map(plan) <- binding.plan,
         true <- plan["issue_id"] == issue_id && plan["generation"] == generation,
         {:ok, boot} <- File.read("/proc/sys/kernel/random/boot_id"),
         boot <- String.trim(boot),
         true <- boot == binding.config.boot_id,
         expires when is_integer(expires) <- plan["expires_epoch_ms"],
         now <- System.system_time(:millisecond),
         true <- now < expires,
         true <- Enum.all?(~w(claim_id actor_id allocation_id phase_id),
                   &(is_binary(plan[&1]) && plan[&1] != "")),
         true <- owner_resource_controls_current?(binding, plan) do
      {:ok, %{"claim_id" => plan["claim_id"], "generation" => generation,
        "boot_id" => boot, "actor_id" => plan["actor_id"],
        "phase_id" => plan["phase_id"], "allocation_id" => plan["allocation_id"],
        "exclusive_writer" => true, "phase_current" => true, "resource_current" => true,
        "observed_unix_ms" => now, "expires_epoch_ms" => expires}}
    else
      _ -> {:hold, :actual_owner_claim_phase_resource_unconfirmed}
    end
  rescue
    _ -> {:hold, :actual_owner_metadata_unreadable}
  end

  defp owner_resource_controls_current?(%{config: %{backend: SymphonyElixir.ExistingLauncherBackend}} = binding, plan) do
    SymphonyElixir.ExistingLauncherBackend.resource_current?(binding, plan)
  end

  defp owner_resource_controls_current?(binding, plan) do
    Enum.all?([{"cpu.max", "cpu_max"}, {"memory.max", "memory_max"},
               {"memory.swap.max", "swap_max"}, {"pids.max", "pids_max"}],
      fn {file, key} ->
        case File.read(Path.join(binding.leaf, file)) do
          {:ok, bytes} -> String.trim(bytes) == plan[key]
          _ -> false
        end
      end)
  end



  @spec completion_review_input(String.t()) :: {:ok, map()} | {:hold, term()}
  def completion_review_input(generation), do: GenServer.call(__MODULE__, {:completion_review_input, generation}, 10_000)

  @spec receive_native_review(map(), map()) :: :ok | {:hold, term()}
  def receive_native_review(auth, current), do: GenServer.call(__MODULE__, {:receive_native_review, auth, current}, 15_000)

  def handle_call({:completion_review_input, generation}, {owner, _}, state) do
    with %{pid: ^owner, job_context: %{generation: ^generation}} <-
           state.running["73eaf815-7a67-4d60-8ebf-5b6545f75d16"],
         %{completion_received: key, owner_services: services} = producer <-
           state.completion_held["32f25387-085c-43f2-99ad-dba4ff28692c"],
         true <- is_binary(key),
         journal <- current_completion_journal(state, producer, services),
         {:ok, record, _digest} <- SymphonyElixir.ReceivingSnapshot.OwnerJournal.current_record(journal) do
      {:reply, {:ok, record}, state}
    else
      _ -> {:reply, {:hold, :actual_independent_review_input_not_bound}, state}
    end
  end

  def handle_call({:receive_native_review, auth, current}, {owner, _}, state) do
    result =
      with %{pid: ^owner, job_context: %{generation: generation} = review_context} = reviewer <-
             state.running["73eaf815-7a67-4d60-8ebf-5b6545f75d16"],
           true <- auth.owner == owner && auth.generation == generation,
           true <- SymphonyElixir.JobLifecycle.registered_sdk_port?(review_context, auth.port, owner),
           true <- String.starts_with?(reviewer.session_id || "", auth.thread_id <> "-"),
           true <- auth.review["reviewer"] == "CIX-142:" <> auth.thread_id,
           %{owner_services: services} = producer <-
             state.completion_held["32f25387-085c-43f2-99ad-dba4ff28692c"],
           journal <- current_completion_journal(state, producer, services),
           {:ok, previous, previous_digest} <- SymphonyElixir.ReceivingSnapshot.OwnerJournal.current_record(journal),
           {:ok, template} <- SymphonyElixir.ExistingLauncherPlan.current_template(producer.job_context.binding.config, producer.issue),
           current <- Map.put(current, "criterion_sha256", template["frozen_receiver_binding"]["criterion_sha256"]),
           gate <- %{"kind" => "review", "verified" => true,
             "record_sha256" => SymphonyElixir.ReceivingSnapshot.OwnerJournal.canonical_digest(previous),
             "review_sha256" => SymphonyElixir.ReceivingSnapshot.OwnerJournal.canonical_digest(auth.review),
             "current_sha256" => SymphonyElixir.ReceivingSnapshot.OwnerJournal.canonical_digest(current)},
           {:ok, accepted} <- SymphonyElixir.ReviewLifecycle.bind_review(previous, auth.review, current, gate),
           true <- SymphonyElixir.ReceivingSnapshot.OwnerJournal.compare_and_retain(journal, previous_digest, accepted) do
        {:accepted, accepted}
      else
        {:hold, why, retained, expected} when is_map(retained) ->
          producer = state.completion_held["32f25387-085c-43f2-99ad-dba4ff28692c"]
          journal = current_completion_journal(state, producer, producer.owner_services)
          case SymphonyElixir.ReceivingSnapshot.OwnerJournal.compare_and_retain(journal, expected, retained) do
            true -> {:hold, {:review_invalidated_and_retained, why}}
            _ -> {:hold, :review_invalidation_receiving_unknown}
          end
        why -> {:hold, {:actual_review_or_cas_not_received, why}}
      end
    case result do
      {:accepted, accepted} ->
        entry = Map.put(state.running["73eaf815-7a67-4d60-8ebf-5b6545f75d16"], :accepted_review, accepted)
        {:reply, :ok, put_in(state.running["73eaf815-7a67-4d60-8ebf-5b6545f75d16"], entry)}
      hold -> {:reply, hold, state}
    end
  end

  defp current_completion_journal(state, producer, services) do
    %{services.owner_journal | owner_getter: fn ->
      owner_metadata_from_state(state, producer.issue.id, producer.job_context.generation, producer)
    end}
  end

  defp collect_selected_producer(%{issue: %{id: "32f25387-085c-43f2-99ad-dba4ff28692c"},
                                   job_context: context} = entry) do
    with :ok <- SymphonyElixir.JobLifecycle.close(context),
         {:ok, proof} <- SymphonyElixir.JobLifecycle.collect(context) do
      Map.put(entry, :completion_proof, proof)
    else
      why -> Map.put(entry, :completion_stop_error, why)
    end
  end
  defp collect_selected_producer(entry), do: entry


  @doc "Resolve a job plan from the actual current manager reservation and owner PID."
  @spec native_job_plan(String.t(), String.t(), pid()) :: {:ok, map()} | {:error, term()}
  def native_job_plan(issue_id, generation, owner) do
    GenServer.call(__MODULE__, {:native_job_plan, issue_id, generation, owner}, 30_000)
  end

  def handle_call({:native_job_plan, issue_id, generation, owner}, _from, state) do
    reply =
      with true <- MapSet.member?(state.claimed, issue_id),
           %{pid: ^owner, native_claim_id: claim, issue: issue} = entry <- state.running[issue_id],
           true <- is_pid(owner) && Process.alive?(owner),
           true <- is_binary(generation) && Regex.match?(~r/\A[0-9a-f]{32}\z/, generation),
           config when is_map(config) <- Application.get_env(:symphony_elixir, :native_job_backend),
           {:ok, template} <- current_native_template(config, issue, entry, generation),
           plan <- template
             |> Map.put("issue_id", issue_id)
             |> Map.put("generation", generation)
             |> Map.put("claim_id", claim)
             |> Map.put("actor_id", issue.identifier <> ":" <> inspect(owner)),
           frozen <- if(issue_id == "32f25387-085c-43f2-99ad-dba4ff28692c",
           do: Map.put(plan["frozen_receiver_binding"], "producer_generation", generation),
           else: get_in(state.completion_held, ["32f25387-085c-43f2-99ad-dba4ff28692c", :job_context, :frozen_receiver_binding])),
           {:ok, frozen} <- SymphonyElixir.ReceiverInputBinding.prepare(frozen),
           plan <- Map.put(plan, "frozen_receiver_binding", frozen),
           true <- is_nil(entry[:job_context]) or
                   get_in(entry, [:job_context, :binding, :plan]) == plan do
        {:ok, plan}
      else
        why -> {:error, {:actual_manager_plan_unconfirmed, why}}
      end
    {:reply, reply, state}
  end

  # A retained actual generation already has its authenticated receiver freeze.
  # Reconstruct against current issued controls and exact current owner state;
  # whole-plan equality above rejects stale or substituted receiving/claims.
  defp current_native_template(config, issue, entry, generation) do
    case Map.get(entry, :job_context) do
      nil -> SymphonyElixir.ExistingLauncherPlan.current_template(config, issue)
      %{generation: ^generation, binding: %{plan: retained}} ->
        with {:ok, issued} <- SymphonyElixir.ExistingLauncherPlan.current_issued_template(config, issue),
             true <- is_map(retained["frozen_receiver_binding"]) do
          {:ok, Map.put(issued, "frozen_receiver_binding", retained["frozen_receiver_binding"])}
        else
          why -> {:error, {:registered_plan_not_current, why}}
        end
      _ -> {:error, :registered_generation_changed}
    end
  end

  @doc false
  @spec start_link(keyword()) :: GenServer.on_start()
  def start_link(opts \\ []) do
    name = Keyword.get(opts, :name, __MODULE__)
    GenServer.start_link(__MODULE__, opts, name: name)
  end

  @impl true
  def init(opts) do
    case Config.settings() do
      {:ok, config} ->
        now_ms = System.monotonic_time(:millisecond)

        state = %State{
          poll_interval_ms: config.polling.interval_ms,
          max_concurrent_agents: config.agent.max_concurrent_agents,
          next_poll_due_at_ms: now_ms,
          poll_check_in_progress: false,
          tick_timer_ref: nil,
          tick_token: nil,
          task_supervisor: Keyword.get(opts, :task_supervisor, SymphonyElixir.TaskSupervisor),
          codex_totals: @empty_codex_totals,
          codex_rate_limits: nil
        }

        run_terminal_workspace_cleanup()
        state = schedule_tick(state, 0)

        {:ok, state}

      {:error, reason} ->
        {:stop, reason}
    end
  end

  @impl true
  def handle_info({:tick, tick_token}, %{tick_token: tick_token} = state)
      when is_reference(tick_token) do
    state = refresh_runtime_config(state)

    state = %{
      state
      | poll_check_in_progress: true,
        next_poll_due_at_ms: nil,
        tick_timer_ref: nil,
        tick_token: nil
    }

    notify_dashboard()
    :ok = schedule_poll_cycle_start()
    {:noreply, state}
  end

  def handle_info({:tick, _tick_token}, state), do: {:noreply, state}

  def handle_info(:tick, state) do
    state = refresh_runtime_config(state)

    state = %{
      state
      | poll_check_in_progress: true,
        next_poll_due_at_ms: nil,
        tick_timer_ref: nil,
        tick_token: nil
    }

    notify_dashboard()
    :ok = schedule_poll_cycle_start()
    {:noreply, state}
  end

  def handle_info(:run_poll_cycle, state) do
    state = refresh_runtime_config(state)
    state = maybe_dispatch(state)
    state = schedule_tick(state, state.poll_interval_ms)
    state = %{state | poll_check_in_progress: false}

    notify_dashboard()
    {:noreply, state}
  end

  def handle_info(
        {:DOWN, ref, :process, _pid, reason},
        %{running: running} = state
      ) do
    case find_issue_id_for_ref(running, ref) do
      nil ->
        {:noreply, state}

      issue_id ->
        {running_entry, state} = pop_running_entry(state, issue_id)
        state = record_session_completion_totals(state, running_entry)
        session_id = running_entry_session_id(running_entry)

        state = handle_agent_down(reason, state, issue_id, running_entry, session_id)

        Logger.info("Agent task finished for issue_id=#{issue_id} session_id=#{session_id} reason=#{inspect(loggable_failure(reason, running_entry))}")

        notify_dashboard()
        {:noreply, state}
    end
  end

  def handle_info({:worker_runtime_info, issue_id, runtime_info}, %{running: running} = state)
      when is_binary(issue_id) and is_map(runtime_info) do
    case Map.get(running, issue_id) do
      nil ->
        {:noreply, state}

      running_entry ->
        updated_running_entry =
          running_entry
          |> maybe_put_runtime_value(:worker_host, runtime_info[:worker_host])
          |> maybe_put_runtime_value(:workspace_path, runtime_info[:workspace_path])
          |> maybe_put_runtime_value(:job_context, runtime_info[:job_context])

        notify_dashboard()
        {:noreply, %{state | running: Map.put(running, issue_id, updated_running_entry)}}
    end
  end

  def handle_info({:agent_failure, issue_id, reason}, state) do
    case Map.get(state.running, issue_id) do
      nil ->
        {:noreply, state}

      entry ->
        {:noreply,
         %{
           state
           | running: Map.put(state.running, issue_id, Map.put(entry, :failure_reason, reason))
         }}
    end
  end

  def handle_info(
        {:codex_worker_update, issue_id, %{event: _, timestamp: _} = update},
        %{running: running} = state
      ) do
    case Map.get(running, issue_id) do
      nil ->
        {:noreply, state}

      running_entry ->
        {updated_running_entry, token_delta} = integrate_codex_update(running_entry, update)

        state =
          state
          |> apply_codex_token_delta(token_delta)
          |> apply_codex_rate_limits(update)

        notify_dashboard()
        state = %{state | running: Map.put(running, issue_id, updated_running_entry)}

        if update.event in [:turn_input_required, :approval_required] do
          {:noreply, stop_and_block_issue(state, issue_id, updated_running_entry, "operator input required")}
        else
          {:noreply, state}
        end
    end
  end

  def handle_info({:codex_worker_update, _issue_id, _update}, state), do: {:noreply, state}

  def handle_info({:retry_issue, issue_id, retry_token}, state) do
    result =
      case pop_retry_attempt_state(state, issue_id, retry_token) do
        {:ok, attempt, metadata, state} -> handle_retry_issue(state, issue_id, attempt, metadata)
        :missing -> {:noreply, state}
      end

    notify_dashboard()
    result
  end

  def handle_info({:retry_issue, _issue_id}, state), do: {:noreply, state}

  def handle_info(msg, state) do
    Logger.debug("Orchestrator ignored message: #{inspect(msg)}")
    {:noreply, state}
  end


  defp handle_agent_down(:normal, state, "73eaf815-7a67-4d60-8ebf-5b6545f75d16" = issue_id,
                         %{accepted_review: accepted, job_context: context} = entry, _session) do
    with %{owner_services: services, completion_record: completion_record} = producer <-
           state.completion_held["32f25387-085c-43f2-99ad-dba4ff28692c"],
         :ok <- SymphonyElixir.JobLifecycle.close(context),
         {:ok, local} <- SymphonyElixir.JobLifecycle.collect(context),
         proof <- local |> Map.put("task_down", true) |> Map.put("claim_id", context.binding.plan["claim_id"]),
         journal <- current_completion_journal(state, producer, services),
         {:ok, current, digest} <- SymphonyElixir.ReceivingSnapshot.OwnerJournal.current_record(journal),
         true <- current == accepted,
         receiver <- completion_record["intent"]["receiver_binding"],
         {:received, comment_id} <- SymphonyElixir.LinearCompletionProvider.receive_review_result(
           context.frozen_receiver_binding["directory"], current, proof, receiver),
         event <- %{"kind" => "actual_independent_review_result_received", "comment_id" => comment_id,
                    "review_stop" => proof, "review_receipt_sha256" => current["review"]["review_receipt_sha256"]},
         received <- Map.update!(current, "history", &(&1 ++ [event])),
         true <- SymphonyElixir.ReceivingSnapshot.OwnerJournal.compare_and_retain(journal, digest, received) do
      held = Map.put(producer, :native_review_result_received, event)
      state = %{state | completion_held: Map.put(state.completion_held, producer.issue.id, held)}
      # The native result is now durable. Retain an integration handoff instead
      # of automatically creating another executor while the source PR is open.
      state
      |> block_issue_from_entry(producer.issue.id, held, "native review received; source integration handoff")
      |> block_issue_from_entry(issue_id, entry, "native review received; source integration handoff")
    else
      why -> block_issue_from_entry(state, issue_id, entry, "native review STOP/result held: #{inspect(why)}")
    end
  end

  defp handle_agent_down(:normal, state, issue_id, running_entry, session_id) do
    if input_required_blocker?(running_entry) do
      block_input_required_agent_down(state, issue_id, running_entry, session_id, :normal)
    else
      case persist_attempt_outcome(running_entry, :normal, false) do
        {:ok, _issue} ->
          running_entry = collect_selected_producer(running_entry)
          owner_state = %{state | completion_held: Map.put(state.completion_held, issue_id, running_entry)}
          owner_getter = fn ->
            owner_metadata_from_state(owner_state, issue_id, running_entry[:job_context][:generation], running_entry)
          end
          {handoff, bound_services} =
            case SymphonyElixir.CompletionHandoff.bind_owner(running_entry, state.claimed, owner_getter) do
              :not_selected -> {:not_selected, nil}
              {:ok, services} ->
                {SymphonyElixir.CompletionHandoff.after_down(issue_id, running_entry, state.claimed, services), services}
              {:hold, _} = hold -> {hold, nil}
            end
          case handoff do
            :not_selected ->
              state
              |> complete_issue(issue_id)
              |> schedule_issue_retry(issue_id, 1, %{
                identifier: running_entry.identifier,
                issue_url: running_entry.issue.url,
                delay_type: :continuation,
                worker_host: Map.get(running_entry, :worker_host),
                workspace_path: Map.get(running_entry, :workspace_path)
              })

            {:received, key, record} ->
              held = running_entry |> Map.put(:completion_received, key) |> Map.put(:completion_record, record) |> Map.put(:owner_services, bound_services)
              %{state | completion_held: Map.put(state.completion_held, issue_id, held)}
            {:hold, why} -> block_issue_from_entry(state, issue_id, running_entry, "completion receiving held: #{inspect(why)}")
            _ -> block_issue_from_entry(state, issue_id, running_entry, "completion receiving unconfirmed")
          end

        {:deferred, pending} ->
          defer_attempt_outcome(state, issue_id, running_entry, pending)

        {:error, _} ->
          block_issue_from_entry(
            state,
            issue_id,
            running_entry,
            "durable failure record unconfirmed"
          )
      end
    end
  end

  defp handle_agent_down(reason, state, issue_id, running_entry, session_id) do
    if input_required_blocker?(running_entry) do
      block_input_required_agent_down(state, issue_id, running_entry, session_id, reason)
    else
      retry_agent_down(state, issue_id, running_entry, session_id, reason)
    end
  end

  defp block_input_required_agent_down(state, issue_id, running_entry, session_id, reason) do
    error =
      if Map.get(running_entry, :failure_context),
        do: "operator input required",
        else: blocker_error(running_entry, "agent exited: #{inspect(reason)}")

    Logger.warning("Agent task blocked for issue_id=#{issue_id} issue_identifier=#{running_entry.identifier} session_id=#{session_id}: #{error}")

    running_entry =
      case persist_attempt_outcome(running_entry, :operator_input_required, true) do
        {:deferred, pending} -> Map.put(running_entry, :pending_outcome, pending)
        _ -> running_entry
      end

    block_issue_from_entry(state, issue_id, running_entry, error)
  end

  defp retry_agent_down(state, issue_id, running_entry, session_id, reason) do
    Logger.warning("Agent task exited for issue_id=#{issue_id} session_id=#{session_id} reason=#{inspect(loggable_failure(reason, running_entry))}; scheduling retry")

    next_attempt = next_retry_attempt_from_running(running_entry)

    case persist_attempt_outcome(
           running_entry,
           Map.get(running_entry, :failure_reason, reason),
           false
         ) do
      {:ok, _issue} ->
        schedule_issue_retry(state, issue_id, next_attempt, %{
          identifier: running_entry.identifier,
          issue_url: running_entry.issue.url,
          error: "agent exited: #{inspect(loggable_failure(reason, running_entry))}",
          worker_host: Map.get(running_entry, :worker_host),
          workspace_path: Map.get(running_entry, :workspace_path)
        })

      {:deferred, pending} ->
        defer_attempt_outcome(state, issue_id, running_entry, pending)

      {:error, _} ->
        block_issue_from_entry(state, issue_id, running_entry, "durable failure hold")
    end
  end

  defp loggable_failure(reason, entry),
    do: if(Map.get(entry, :failure_context), do: :durable_failure, else: reason)

  defp persist_attempt_outcome(
         %{issue: issue, failure_context: %{record: record, authority: binding}},
         reason,
         blocked
       ) do
    next =
      if(reason == :normal,
        do: FailureIsolation.continue(record),
        else: FailureIsolation.finish(record, reason, blocked)
      )

    if is_map(next) do
      pending = %{
        record: next,
        expected: record,
        authority: binding,
        readback_only: false,
        reason: reason
      }

      case Tracker.persist_failure_record(issue, next, record, binding) do
        {:ok, _verified} ->
          if next["status"] == "blocked", do: {:error, :durable_failure_hold}, else: {:ok, issue}

        {:error, :linear_rate_limit_backoff} ->
          {:deferred, pending}

        {:error, {:failure_record_readback_deferred, :linear_rate_limit_backoff}} ->
          {:deferred, %{pending | readback_only: true}}

        {:error, {:failure_record_prewrite_unconfirmed, _}} ->
          {:deferred, Map.put(pending, :unconfirmed, true)}

        {:error, {:failure_record_readback_unconfirmed, _}} ->
          {:deferred, pending |> Map.put(:readback_only, true) |> Map.put(:unconfirmed, true)}

        _ ->
          {:error, :durable_failure_hold}
      end
    else
      {:error, :durable_failure_hold}
    end
  end

  defp persist_attempt_outcome(%{issue: issue}, _reason, _blocked), do: {:ok, issue}
  defp persist_attempt_outcome(_entry, _reason, _blocked), do: {:error, :missing_issue}

  defp prepare_durable_attempt(issue) do
    case Tracker.bind_failure_authority() do
      nil ->
        {:ok, nil}

      binding ->
        with {:ok, record} <- Tracker.fetch_failure_record(issue, binding),
             {:ok, scoped} <- FailureIsolation.scope(record, issue.id, binding.context),
             {:ok, next} <- FailureIsolation.begin_attempt(scoped) do
          case Tracker.persist_failure_record(issue, next, record, binding) do
            {:ok, _verified} ->
              {:ok, %{record: next, authority: binding}}

            {:error, :linear_rate_limit_backoff} ->
              {:deferred, binding}

            {:error, {:failure_record_readback_deferred, :linear_rate_limit_backoff}} ->
              {:pending_admission,
               %{
                 record: next,
                 expected: record,
                 authority: binding,
                 readback_only: true,
                 reason: :admission
               }}

            {:error, {:failure_record_readback_unconfirmed, _}} ->
              {:pending_admission,
               %{
                 record: next,
                 expected: record,
                 authority: binding,
                 readback_only: true,
                 reason: :admission,
                 unconfirmed: true
               }}

            _ ->
              {:error, %{record: next, authority: binding}}
          end
        else
          {:error, :linear_rate_limit_backoff} -> {:deferred, binding}
          _ -> {:error, %{authority: binding}}
        end
    end
  end

  defp defer_attempt_outcome(state, issue_id, entry, pending, resume \\ :retry) do
    pending = Map.put(pending, :resume, resume)

    block_issue_from_entry(
      state,
      issue_id,
      Map.put(entry, :pending_outcome, pending),
      if(Map.get(pending, :unconfirmed, false),
        do: "durable failure record unconfirmed",
        else: "tracker outcome persistence deferred"
      )
    )
  end

  defp reconcile_deferred_outcomes(state) do
    Enum.reduce(state.blocked, state, fn
      {issue_id, %{pending_outcome: pending, issue: %Issue{} = issue} = entry}, acc
      when is_map(pending) ->
        if predecessor_stopped?(Map.get(entry, :predecessor_pid)) do
          binding =
            Map.put(pending.authority, :failure_record_readback_only, pending.readback_only)

          case Tracker.persist_failure_record(issue, pending.record, pending.expected, binding) do
            {:ok, _} ->
              if pending.reason == :admission do
                reconcile_deferred_admission(acc, issue, entry, pending)
              else
                if pending.record["status"] == "blocked" do
                  updated = %{
                    entry
                    | pending_outcome: nil,
                      failure_context: %{record: pending.record, authority: pending.authority}
                  }

                  updated =
                    if entry.error == "tracker outcome persistence deferred",
                      do: %{updated | error: "durable failure hold"},
                      else: updated

                  put_in(acc.blocked[issue_id], updated)
                else
                  released = release_issue_claim(acc, issue_id)

                  if Map.get(pending, :resume) == :release do
                    released
                  else
                    released =
                      if pending.reason == :normal,
                        do: complete_issue(released, issue_id),
                        else: released

                    schedule_issue_retry(
                      released,
                      issue_id,
                      if(pending.reason == :normal,
                        do: 1,
                        else: next_retry_attempt_from_running(entry)
                      ),
                      %{
                        identifier: entry.identifier,
                        issue_url: issue.url,
                        worker_host: Map.get(entry, :worker_host),
                        workspace_path: Map.get(entry, :workspace_path),
                        delay_type: if(pending.reason == :normal, do: :continuation, else: :failure)
                      }
                    )
                  end
                end
              end

            {:error, :linear_rate_limit_backoff} ->
              acc

            {:error, {:failure_record_prewrite_unconfirmed, _}} ->
              # This failed read precedes the callback; preserve send knowledge.
              acc

            {:error, {:failure_record_readback_deferred, :linear_rate_limit_backoff}} ->
              put_in(acc.blocked[issue_id].pending_outcome.readback_only, true)

            _ ->
              # An uncertain issued write remains readback-only; never retry it.
              updated = put_in(acc.blocked[issue_id].pending_outcome.readback_only, true)

              if entry.error == "tracker outcome persistence deferred",
                do: put_in(updated.blocked[issue_id].error, "durable failure record unconfirmed"),
                else: updated
          end
        else
          acc
        end

      _, acc ->
        acc
    end)
  end

  defp reconcile_deferred_admission(state, issue, entry, pending) do
    # The exact start event is already verified. Recheck ordinary eligibility
    # immediately before spawning, without issuing another start mutation.
    case refresh_issue_for_dispatch(issue) do
      {:ok, %Issue{} = refreshed} ->
        released = release_issue_claim(state, issue.id)
        terminal_states = terminal_state_set()

        dependencies_clear =
          Enum.all?(refreshed.blocked_by, fn
            %{state: blocker_state} -> terminal_issue_state?(blocker_state, terminal_states)
            _ -> false
          end)

        if admission_allowed?(refreshed) and dependencies_clear and
             should_dispatch_issue?(refreshed, released, active_state_set(), terminal_states) do
          case select_worker_host(released, Map.get(entry, :worker_host)) do
            :no_worker_capacity ->
              state

            host ->
              spawn_issue_on_worker_host(
                released,
                refreshed,
                Map.get(entry, :retry_attempt),
                self(),
                host,
                %{record: pending.record, authority: pending.authority}
              )
          end
        else
          state
        end

      _ ->
        state
    end
  end

  defp maybe_dispatch(%State{} = state) do
    state =
      state
      |> reconcile_deferred_outcomes()
      |> reconcile_running_issues()
      |> reconcile_blocked_issues()

    with :ok <- Config.validate!(),
         {:ok, issues} <- Tracker.fetch_issues_by_states(Config.settings!().tracker.active_states),
         true <- available_slots(state) > 0 do
      choose_issues(issues, state)
    else
      {:error, :missing_linear_api_token} ->
        Logger.error("Tracker API token missing in WORKFLOW.md")
        state

      {:error, :missing_linear_project_slug} ->
        Logger.error("Tracker project scope missing in WORKFLOW.md")
        state

      {:error, :missing_tracker_kind} ->
        Logger.error("Tracker kind missing in WORKFLOW.md")

        state

      {:error, {:unsupported_tracker_kind, kind}} ->
        Logger.error("Unsupported tracker kind in WORKFLOW.md: #{inspect(kind)}")

        state

      {:error, {:invalid_workflow_config, message}} ->
        Logger.error("Invalid WORKFLOW.md config: #{message}")
        state

      {:error, {:missing_workflow_file, path, reason}} ->
        Logger.error("Missing WORKFLOW.md at #{path}: #{inspect(reason)}")
        state

      {:error, :workflow_front_matter_not_a_map} ->
        Logger.error("Failed to parse WORKFLOW.md: workflow front matter must decode to a map")
        state

      {:error, {:workflow_parse_error, reason}} ->
        Logger.error("Failed to parse WORKFLOW.md: #{inspect(reason)}")
        state

      {:error, reason} ->
        Logger.error("Failed to fetch from issue tracker: #{inspect(reason)}")
        state

      false ->
        state
    end
  end

  defp reconcile_running_issues(%State{} = state) do
    state = reconcile_stalled_running_issues(state)
    running_ids = Map.keys(state.running)

    if running_ids == [] do
      state
    else
      case Tracker.fetch_issues_by_ids(running_ids) do
        {:ok, issues} ->
          issues
          |> reconcile_running_issue_states(
            state,
            active_state_set(),
            terminal_state_set()
          )
          |> reconcile_missing_running_issue_ids(running_ids, issues)

        {:error, reason} ->
          Logger.debug("Failed to refresh running issue states: #{inspect(reason)}; keeping active workers")

          state
      end
    end
  end

  defp reconcile_blocked_issues(%State{} = state) do
    blocked_ids = Map.keys(state.blocked)

    if blocked_ids == [] do
      state
    else
      case Tracker.fetch_issues_by_ids(blocked_ids) do
        {:ok, issues} ->
          issues
          |> reconcile_blocked_issue_states(
            state,
            active_state_set(),
            terminal_state_set()
          )
          |> reconcile_missing_blocked_issue_ids(blocked_ids, issues)

        {:error, reason} ->
          Logger.debug("Failed to refresh blocked issue states: #{inspect(reason)}; keeping blocked issues")

          state
      end
    end
  end

  @doc false
  @spec reconcile_issue_states_for_test([Issue.t()], term()) :: term()
  def reconcile_issue_states_for_test(issues, %State{} = state) when is_list(issues) do
    reconcile_running_issue_states(issues, state, active_state_set(), terminal_state_set())
  end

  def reconcile_issue_states_for_test(issues, state) when is_list(issues) do
    reconcile_running_issue_states(issues, state, active_state_set(), terminal_state_set())
  end

  @doc false
  @spec reconcile_blocked_issue_states_for_test([Issue.t()], term()) :: term()
  def reconcile_blocked_issue_states_for_test(issues, %State{} = state) when is_list(issues) do
    reconcile_blocked_issue_states(issues, state, active_state_set(), terminal_state_set())
  end

  @doc false
  @spec handle_retry_issue_lookup_for_test(
          Issue.t(),
          term(),
          String.t(),
          non_neg_integer(),
          map()
        ) ::
          term()
  def handle_retry_issue_lookup_for_test(
        %Issue{} = issue,
        %State{} = state,
        issue_id,
        attempt,
        metadata
      )
      when is_binary(issue_id) and is_integer(attempt) and attempt >= 0 and is_map(metadata) do
    {:noreply, updated_state} =
      handle_retry_issue_lookup(issue, state, issue_id, attempt, metadata)

    updated_state
  end

  @doc false
  @spec should_dispatch_issue_for_test(Issue.t(), term()) :: boolean()
  def should_dispatch_issue_for_test(%Issue{} = issue, %State{} = state) do
    should_dispatch_issue?(issue, state, active_state_set(), terminal_state_set())
  end

  @doc false
  @spec revalidate_issue_for_dispatch_for_test(Issue.t(), ([String.t()] -> term())) ::
          {:ok, Issue.t()} | {:skip, Issue.t() | :missing} | {:error, term()}
  def revalidate_issue_for_dispatch_for_test(%Issue{} = issue, issue_fetcher)
      when is_function(issue_fetcher, 1) do
    revalidate_issue_for_dispatch(issue, issue_fetcher, terminal_state_set())
  end

  @doc false
  @spec sort_issues_for_dispatch_for_test([Issue.t()]) :: [Issue.t()]
  def sort_issues_for_dispatch_for_test(issues) when is_list(issues) do
    sort_issues_for_dispatch(issues)
  end

  @doc false
  @spec select_worker_host_for_test(term(), String.t() | nil) ::
          String.t() | nil | :no_worker_capacity
  def select_worker_host_for_test(%State{} = state, preferred_worker_host) do
    select_worker_host(state, preferred_worker_host)
  end

  defp reconcile_running_issue_states([], state, _active_states, _terminal_states), do: state

  defp reconcile_running_issue_states([issue | rest], state, active_states, terminal_states) do
    reconcile_running_issue_states(
      rest,
      reconcile_issue_state(issue, state, active_states, terminal_states),
      active_states,
      terminal_states
    )
  end

  defp reconcile_issue_state(%Issue{} = issue, state, active_states, terminal_states) do
    cond do
      terminal_issue_state?(issue.state, terminal_states) ->
        Logger.info("Issue moved to terminal state: #{issue_context(issue)} state=#{issue.state}; stopping active agent")

        terminate_tracker_issue(state, issue.id, true)

      !issue_routable?(issue) ->
        Logger.info("Issue no longer routed to this worker: #{issue_context(issue)} assignee=#{inspect(issue.assignee_id)}; stopping active agent")

        terminate_tracker_issue(state, issue.id, false)

      active_issue_state?(issue.state, active_states) ->
        refresh_running_issue_state(state, issue)

      true ->
        Logger.info("Issue moved to non-active state: #{issue_context(issue)} state=#{issue.state}; stopping active agent")

        terminate_tracker_issue(state, issue.id, false)
    end
  end

  defp reconcile_issue_state(_issue, state, _active_states, _terminal_states), do: state

  defp reconcile_blocked_issue_states([], state, _active_states, _terminal_states), do: state

  defp reconcile_blocked_issue_states([issue | rest], state, active_states, terminal_states) do
    reconcile_blocked_issue_states(
      rest,
      reconcile_blocked_issue_state(issue, state, active_states, terminal_states),
      active_states,
      terminal_states
    )
  end

  defp reconcile_blocked_issue_state(%Issue{} = issue, state, active_states, terminal_states) do
    cond do
      not is_nil(get_in(state.blocked, [issue.id, :pending_outcome])) ->
        state

      terminal_issue_state?(issue.state, terminal_states) ->
        Logger.info("Blocked issue moved to terminal state: #{issue_context(issue)} state=#{issue.state}; releasing block")

        cleanup_issue_workspace(issue, Map.get(state.blocked, issue.id, %{}))
        release_issue_claim(state, issue.id)

      !issue_routable?(issue) ->
        Logger.info("Blocked issue no longer routed to this worker: #{issue_context(issue)} assignee=#{inspect(issue.assignee_id)}; releasing block")

        release_issue_claim(state, issue.id)

      active_issue_state?(issue.state, active_states) ->
        state |> refresh_blocked_issue_state(issue) |> reconcile_durable_hold(issue)

      true ->
        Logger.info("Blocked issue moved to non-active state: #{issue_context(issue)} state=#{issue.state}; releasing block")

        release_issue_claim(state, issue.id)
    end
  end

  defp reconcile_blocked_issue_state(_issue, state, _active_states, _terminal_states), do: state

  defp reconcile_durable_hold(state, issue) do
    entry = Map.get(state.blocked, issue.id, %{})

    with %{authority: binding} <- Map.get(entry, :failure_context),
         false <- Map.has_key?(state.running, issue.id),
         true <- predecessor_stopped?(Map.get(entry, :predecessor_pid)),
         {:ok, record} <- Tracker.fetch_failure_record(issue, binding),
         {:ok, %{"status" => "idle"}} <- FailureIsolation.scope(record, issue.id, binding.context) do
      release_issue_claim(state, issue.id)
    else
      _ -> state
    end
  end

  defp predecessor_stopped?(nil), do: true

  defp predecessor_stopped?(pid) when is_pid(pid) and node(pid) == node(),
    do: not Process.alive?(pid)

  defp predecessor_stopped?(_), do: false

  defp reconcile_missing_running_issue_ids(%State{} = state, requested_issue_ids, issues)
       when is_list(requested_issue_ids) and is_list(issues) do
    visible_issue_ids =
      issues
      |> Enum.flat_map(fn
        %Issue{id: issue_id} when is_binary(issue_id) -> [issue_id]
        _ -> []
      end)
      |> MapSet.new()

    Enum.reduce(requested_issue_ids, state, fn issue_id, state_acc ->
      if MapSet.member?(visible_issue_ids, issue_id) do
        state_acc
      else
        log_missing_running_issue(state_acc, issue_id)
        terminate_tracker_issue(state_acc, issue_id, false)
      end
    end)
  end

  defp reconcile_missing_running_issue_ids(state, _requested_issue_ids, _issues), do: state

  defp reconcile_missing_blocked_issue_ids(%State{} = state, requested_issue_ids, issues)
       when is_list(requested_issue_ids) and is_list(issues) do
    visible_issue_ids =
      issues
      |> Enum.flat_map(fn
        %Issue{id: issue_id} when is_binary(issue_id) -> [issue_id]
        _ -> []
      end)
      |> MapSet.new()

    Enum.reduce(requested_issue_ids, state, fn issue_id, state_acc ->
      if MapSet.member?(visible_issue_ids, issue_id) or
           not is_nil(get_in(state_acc.blocked, [issue_id, :pending_outcome])) do
        state_acc
      else
        Logger.info("Blocked issue no longer visible during state refresh: issue_id=#{issue_id}; releasing block")

        release_issue_claim(state_acc, issue_id)
      end
    end)
  end

  defp reconcile_missing_blocked_issue_ids(state, _requested_issue_ids, _issues), do: state

  defp log_missing_running_issue(%State{} = state, issue_id) when is_binary(issue_id) do
    case Map.get(state.running, issue_id) do
      %{identifier: identifier} ->
        Logger.info("Issue no longer visible during running-state refresh: issue_id=#{issue_id} issue_identifier=#{identifier}; stopping active agent")

      _ ->
        Logger.info("Issue no longer visible during running-state refresh: issue_id=#{issue_id}; stopping active agent")
    end
  end

  defp log_missing_running_issue(_state, _issue_id), do: :ok

  defp refresh_running_issue_state(%State{} = state, %Issue{} = issue) do
    case Map.get(state.running, issue.id) do
      %{issue: _} = running_entry ->
        %{state | running: Map.put(state.running, issue.id, %{running_entry | issue: issue})}

      _ ->
        state
    end
  end

  defp refresh_blocked_issue_state(%State{} = state, %Issue{} = issue) do
    case Map.get(state.blocked, issue.id) do
      %{issue: _} = blocked_entry ->
        %{state | blocked: Map.put(state.blocked, issue.id, %{blocked_entry | issue: issue})}

      _ ->
        state
    end
  end

  defp terminate_tracker_issue(state, issue_id, cleanup_workspace) do
    case Map.get(state.running, issue_id) do
      %{failure_context: %{authority: _}} = entry ->
        case confirm_stalled_worker_stop(entry, state.task_supervisor) do
          :ok ->
            stopped = terminate_running_issue(state, issue_id, cleanup_workspace)

            case persist_attempt_outcome(entry, Map.get(entry, :failure_reason, :normal), false) do
              {:ok, _} ->
                stopped

              {:deferred, pending} ->
                defer_attempt_outcome(stopped, issue_id, entry, pending, :release)

              {:error, _} ->
                block_issue_from_entry(stopped, issue_id, entry, "durable failure hold")
            end

          {:error, _} ->
            held = block_issue_from_entry(state, issue_id, entry, "worker stop unconfirmed")
            %{held | running: state.running}
        end

      _ ->
        terminate_running_issue(state, issue_id, cleanup_workspace)
    end
  end

  defp terminate_running_issue(%State{} = state, issue_id, cleanup_workspace) do
    case Map.get(state.running, issue_id) do
      nil ->
        release_issue_claim(state, issue_id)

      %{pid: pid, ref: ref, identifier: identifier} = running_entry ->
        state = record_session_completion_totals(state, running_entry)

        stop_running_task(pid, ref, state.task_supervisor)

        if cleanup_workspace do
          cleanup_issue_workspace(Map.get(running_entry, :issue, identifier), running_entry)
        end

        %{
          state
          | running: Map.delete(state.running, issue_id),
            claimed: MapSet.delete(state.claimed, issue_id),
            blocked: Map.delete(state.blocked, issue_id),
            retry_attempts: Map.delete(state.retry_attempts, issue_id)
        }

      _ ->
        release_issue_claim(state, issue_id)
    end
  end

  defp reconcile_stalled_running_issues(%State{} = state) do
    timeout_ms = Config.settings!().codex.stall_timeout_ms

    cond do
      timeout_ms <= 0 ->
        state

      map_size(state.running) == 0 ->
        state

      true ->
        now = DateTime.utc_now()

        Enum.reduce(state.running, state, fn {issue_id, running_entry}, state_acc ->
          maybe_restart_stalled_issue(state_acc, issue_id, running_entry, now, timeout_ms)
        end)
    end
  end

  defp maybe_restart_stalled_issue(state, issue_id, running_entry, now, timeout_ms) do
    if Map.has_key?(state.blocked, issue_id) do
      state
    else
      restart_stalled_issue(state, issue_id, running_entry, now, timeout_ms)
    end
  end

  defp restart_stalled_issue(state, issue_id, running_entry, now, timeout_ms) do
    elapsed_ms = stall_elapsed_ms(running_entry, now)

    if is_integer(elapsed_ms) and elapsed_ms > timeout_ms do
      identifier = Map.get(running_entry, :identifier, issue_id)
      session_id = running_entry_session_id(running_entry)

      if input_required_blocker?(running_entry) do
        error =
          blocker_error(
            running_entry,
            "stalled for #{elapsed_ms}ms after Codex requested operator input"
          )

        Logger.warning("Issue blocked: issue_id=#{issue_id} issue_identifier=#{identifier} session_id=#{session_id} elapsed_ms=#{elapsed_ms}; #{error}")

        state
        |> record_session_completion_totals(running_entry)
        |> stop_and_block_issue(issue_id, running_entry, error)
      else
        Logger.warning("Issue stalled: issue_id=#{issue_id} issue_identifier=#{identifier} session_id=#{session_id} elapsed_ms=#{elapsed_ms}; restarting with backoff")

        next_attempt = next_retry_attempt_from_running(running_entry)

        case confirm_stalled_worker_stop(running_entry, state.task_supervisor) do
          :ok ->
            stopped = terminate_running_issue(state, issue_id, false)

            case persist_attempt_outcome(running_entry, :stalled_without_progress, false) do
              {:ok, _} ->
                schedule_issue_retry(stopped, issue_id, next_attempt, %{
                  identifier: identifier,
                  issue_url: running_entry.issue.url,
                  error: "stalled without progress"
                })

              {:deferred, pending} ->
                defer_attempt_outcome(stopped, issue_id, running_entry, pending)

              {:error, _} ->
                block_issue_from_entry(stopped, issue_id, running_entry, "durable failure hold")
            end

          {:error, _} ->
            held =
              block_issue_from_entry(state, issue_id, running_entry, "worker stop unconfirmed")

            %{held | running: state.running}
        end
      end
    else
      state
    end
  end

  defp confirm_stalled_worker_stop(%{pid: pid} = entry, supervisor)
       when is_pid(pid) and node(pid) == node() do
    monitor = Process.monitor(pid)

    try do
      stop_running_task(pid, Map.get(entry, :ref), supervisor)

      receive do
        {:DOWN, ^monitor, :process, ^pid, _reason} -> :ok
      after
        1_000 ->
          if Process.alive?(pid), do: {:error, :worker_stop_unconfirmed}, else: :ok
      end
    catch
      :exit, _ ->
        if Process.alive?(pid), do: {:error, :worker_stop_unconfirmed}, else: :ok
    after
      Process.demonitor(monitor, [:flush])
    end
  end

  defp confirm_stalled_worker_stop(_entry, _supervisor),
    do: {:error, :worker_stop_unconfirmed}

  defp stall_elapsed_ms(running_entry, now) do
    running_entry
    |> last_activity_timestamp()
    |> case do
      %DateTime{} = timestamp ->
        max(0, DateTime.diff(now, timestamp, :millisecond))

      _ ->
        nil
    end
  end

  defp last_activity_timestamp(running_entry) when is_map(running_entry) do
    Map.get(running_entry, :last_codex_timestamp) || Map.get(running_entry, :started_at)
  end

  defp last_activity_timestamp(_running_entry), do: nil

  defp input_required_blocker?(running_entry) when is_map(running_entry) do
    Map.get(running_entry, :last_codex_event) in [:turn_input_required, :approval_required] or
      not is_nil(input_required_completion_outcome(Map.get(running_entry, :completion))) or
      codex_message_method(Map.get(running_entry, :last_codex_message)) ==
        "mcpServer/elicitation/request"
  end

  defp input_required_blocker?(_running_entry), do: false

  defp input_required_completion_outcome(completion) when is_map(completion) do
    outcome = Map.get(completion, :outcome) || Map.get(completion, "outcome")
    normalize_input_required_outcome(outcome)
  end

  defp input_required_completion_outcome(_completion), do: nil

  defp normalize_input_required_outcome(outcome)
       when outcome in [:input_required, :needs_input, :approval_required],
       do: outcome

  defp normalize_input_required_outcome(outcome) when is_binary(outcome) do
    case outcome do
      "input_required" -> :input_required
      "needs_input" -> :needs_input
      "approval_required" -> :approval_required
      _ -> nil
    end
  end

  defp normalize_input_required_outcome(_outcome), do: nil

  defp blocker_error(running_entry, fallback) when is_map(running_entry) do
    codex_event_blocker_error(Map.get(running_entry, :last_codex_event)) ||
      completion_blocker_error(Map.get(running_entry, :completion)) ||
      codex_message_blocker_error(Map.get(running_entry, :last_codex_message)) ||
      fallback
  end

  defp blocker_error(_running_entry, fallback), do: fallback

  defp codex_event_blocker_error(:turn_input_required), do: "codex turn requires operator input"
  defp codex_event_blocker_error(:approval_required), do: "codex turn requires approval"
  defp codex_event_blocker_error(_event), do: nil

  defp completion_blocker_error(completion) do
    case input_required_completion_outcome(completion) do
      outcome when outcome in [:input_required, :needs_input] ->
        "codex turn requires operator input"

      :approval_required ->
        "codex turn requires approval"

      nil ->
        nil
    end
  end

  defp codex_message_blocker_error(message) do
    if codex_message_method(message) == "mcpServer/elicitation/request" do
      "codex MCP elicitation requires operator input"
    end
  end

  defp codex_message_method(%{message: %{"method" => method}}) when is_binary(method), do: method
  defp codex_message_method(%{message: %{method: method}}) when is_binary(method), do: method
  defp codex_message_method(%{"method" => method}) when is_binary(method), do: method
  defp codex_message_method(%{method: method}) when is_binary(method), do: method
  defp codex_message_method(_message), do: nil

  defp terminate_task(pid, task_supervisor) when is_pid(pid) do
    case Task.Supervisor.terminate_child(task_supervisor, pid) do
      :ok ->
        :ok

      {:error, :not_found} ->
        Process.exit(pid, :shutdown)
    end
  end

  defp terminate_task(_pid, _task_supervisor), do: :ok

  defp stop_running_task(pid, ref, task_supervisor) do
    if is_pid(pid) do
      terminate_task(pid, task_supervisor)
    end

    if is_reference(ref) do
      Process.demonitor(ref, [:flush])
    end

    :ok
  end

  defp stop_and_block_issue(%State{} = state, issue_id, running_entry, error) do
    running_entry =
      case persist_attempt_outcome(running_entry, :operator_input_required, true) do
        {:deferred, pending} -> Map.put(running_entry, :pending_outcome, pending)
        _ -> running_entry
      end

    stop_running_task(
      Map.get(running_entry, :pid),
      Map.get(running_entry, :ref),
      state.task_supervisor
    )

    block_issue_from_entry(state, issue_id, running_entry, error)
  end

  defp block_issue_from_entry(%State{} = state, issue_id, running_entry, error) do
    blocked_entry = %{
      issue_id: issue_id,
      job_context: Map.get(running_entry, :job_context),
      failure_context: Map.get(running_entry, :failure_context),
      pending_outcome: Map.get(running_entry, :pending_outcome),
      retry_attempt: Map.get(running_entry, :retry_attempt),
      predecessor_pid: Map.get(running_entry, :pid),
      identifier: Map.get(running_entry, :identifier, issue_id),
      issue: Map.get(running_entry, :issue),
      worker_host: Map.get(running_entry, :worker_host),
      workspace_path: Map.get(running_entry, :workspace_path),
      session_id: running_entry_session_id(running_entry),
      error: error,
      blocked_at: DateTime.utc_now(),
      last_codex_message: Map.get(running_entry, :last_codex_message),
      last_codex_event: Map.get(running_entry, :last_codex_event),
      last_codex_timestamp: Map.get(running_entry, :last_codex_timestamp)
    }

    %{
      state
      | running: Map.delete(state.running, issue_id),
        retry_attempts: Map.delete(state.retry_attempts, issue_id),
        claimed: MapSet.put(state.claimed, issue_id),
        blocked: Map.put(state.blocked, issue_id, blocked_entry)
    }
  end

  defp choose_issues(issues, state) do
    active_states = active_state_set()
    terminal_states = terminal_state_set()

    issues
    |> sort_issues_for_dispatch()
    |> Enum.reduce(state, fn issue, state_acc ->
      if should_dispatch_issue?(issue, state_acc, active_states, terminal_states) do
        dispatch_issue(state_acc, issue)
      else
        state_acc
      end
    end)
  end

  defp sort_issues_for_dispatch(issues) when is_list(issues) do
    Enum.sort_by(issues, fn
      %Issue{} = issue ->
        {priority_rank(issue.priority), issue_created_at_sort_key(issue), issue.identifier || issue.id || ""}

      _ ->
        {priority_rank(nil), issue_created_at_sort_key(nil), ""}
    end)
  end

  defp priority_rank(priority) when is_integer(priority) and priority in 1..4, do: priority
  defp priority_rank(_priority), do: 5

  defp issue_created_at_sort_key(%Issue{created_at: %DateTime{} = created_at}) do
    DateTime.to_unix(created_at, :microsecond)
  end

  defp issue_created_at_sort_key(%Issue{}), do: 9_223_372_036_854_775_807
  defp issue_created_at_sort_key(_issue), do: 9_223_372_036_854_775_807

  defp should_dispatch_issue?(
         %Issue{} = issue,
         %State{running: running, claimed: claimed, blocked: blocked} = state,
         active_states,
         terminal_states
       ) do
    admission_allowed?(issue) and
      candidate_issue?(issue, active_states, terminal_states) and
      selected_bootstrap_start?(issue, state) and
      !MapSet.member?(claimed, issue.id) and
      !Map.has_key?(running, issue.id) and
      !Map.has_key?(blocked, issue.id) and
      available_slots(state) > 0 and
      state_slots_available?(issue, running) and
      worker_slots_available?(state)
  end

  defp should_dispatch_issue?(_issue, _state, _active_states, _terminal_states), do: false

  defp state_slots_available?(%Issue{state: issue_state}, running) when is_map(running) do
    limit = Config.max_concurrent_agents_for_state(issue_state)
    used = running_issue_count_for_state(running, issue_state)
    limit > used
  end

  defp state_slots_available?(_issue, _running), do: false

  defp running_issue_count_for_state(running, issue_state) when is_map(running) do
    normalized_state = normalize_issue_state(issue_state)

    Enum.count(running, fn
      {_id, %{issue: %Issue{state: state_name}}} ->
        normalize_issue_state(state_name) == normalized_state

      _ ->
        false
    end)
  end

  defp candidate_issue?(
         %Issue{
           id: id,
           identifier: identifier,
           title: title,
           state: state_name
         } = issue,
         active_states,
         terminal_states
       )
       when is_binary(id) and is_binary(identifier) and is_binary(title) and is_binary(state_name) do
    Enum.all?([id, identifier, title, state_name], &present_string?/1) and
      issue_routable?(issue) and
      active_issue_state?(state_name, active_states) and
      !terminal_issue_state?(state_name, terminal_states)
  end

  defp candidate_issue?(_issue, _active_states, _terminal_states), do: false

  defp issue_routable?(%Issue{} = issue) do
    Issue.routable?(issue, Config.settings!().tracker.required_labels) || selected_bootstrap_routable?(issue)
  end


  defp selected_bootstrap_routable?(%Issue{id: id, labels: labels, blocked_by: blockers} = issue)
       when id in ["32f25387-085c-43f2-99ad-dba4ff28692c", "73eaf815-7a67-4d60-8ebf-5b6545f75d16"] do
    role = if id == "32f25387-085c-43f2-99ad-dba4ff28692c", do: "engineering", else: "review"
    with true <- role in labels,
         config when is_map(config) <- Application.get_env(:symphony_elixir, :native_job_backend),
         {:ok, _} <- SymphonyElixir.ExistingLauncherPlan.current_template(config, issue) do
      Enum.all?(blockers, fn
        %{state: state_name} = blocker ->
          terminal_issue_state?(state_name, terminal_state_set()) ||
            blocker[:id] == "0f0aaa27-701d-42ee-95b4-ac4ec96db428" ||
            (id == "73eaf815-7a67-4d60-8ebf-5b6545f75d16" &&
               blocker[:id] == "32f25387-085c-43f2-99ad-dba4ff28692c")
        _ -> false
      end)
    else
      _ -> false
    end
  end
  defp selected_bootstrap_routable?(_), do: false

  defp selected_bootstrap_start?(%{id: "73eaf815-7a67-4d60-8ebf-5b6545f75d16"}, state) do
    case state.completion_held["32f25387-085c-43f2-99ad-dba4ff28692c"] do
      %{completion_received: key, completion_proof: proof} ->
        is_binary(key) && proof["os_reaped"] == true &&
          proof["complete_local_registry"] == true && proof["unknown_external_effects"] == false
      _ -> false
    end
  end
  defp selected_bootstrap_start?(_, _), do: true

  defp terminal_issue_state?(state_name, terminal_states) when is_binary(state_name) do
    MapSet.member?(terminal_states, normalize_issue_state(state_name))
  end

  defp terminal_issue_state?(_state_name, _terminal_states), do: false

  defp present_string?(value) when is_binary(value), do: String.trim(value) != ""
  defp present_string?(_value), do: false

  defp active_issue_state?(state_name, active_states) when is_binary(state_name) do
    MapSet.member?(active_states, normalize_issue_state(state_name))
  end

  defp normalize_issue_state(state_name) when is_binary(state_name) do
    String.downcase(String.trim(state_name))
  end

  defp terminal_state_set do
    Config.settings!().tracker.terminal_states
    |> Enum.map(&normalize_issue_state/1)
    |> Enum.filter(&(&1 != ""))
    |> MapSet.new()
  end

  defp active_state_set do
    Config.settings!().tracker.active_states
    |> Enum.map(&normalize_issue_state/1)
    |> Enum.filter(&(&1 != ""))
    |> MapSet.new()
  end

  defp dispatch_issue(%State{} = state, issue, attempt \\ nil, preferred_worker_host \\ nil) do
    case refresh_issue_for_dispatch(issue) do
      {:ok, %Issue{} = refreshed_issue} ->
        do_dispatch_issue(state, refreshed_issue, attempt, preferred_worker_host)

      {:skip, _reason} ->
        state

      {:error, _reason} ->
        state
    end
  end

  defp refresh_issue_for_dispatch(issue) do
    case revalidate_issue_for_dispatch(
           issue,
           &Tracker.fetch_issues_by_ids/1,
           terminal_state_set()
         ) do
      {:ok, %Issue{} = refreshed_issue} ->
        {:ok, refreshed_issue}

      {:skip, :missing} ->
        Logger.info("Skipping dispatch; issue no longer active or visible: #{issue_context(issue)}")

        {:skip, :missing}

      {:skip, %Issue{} = refreshed_issue} ->
        Logger.info("Skipping stale dispatch after issue refresh: #{issue_context(refreshed_issue)} state=#{inspect(refreshed_issue.state)} blocked_by=#{length(refreshed_issue.blocked_by)}")

        {:skip, refreshed_issue}

      {:error, reason} ->
        Logger.warning("Skipping dispatch; issue refresh failed for #{issue_context(issue)}: #{inspect(reason)}")

        {:error, reason}
    end
  end

  defp do_dispatch_issue(%State{} = state, issue, attempt, preferred_worker_host, retry_metadata \\ %{}) do
    if admission_allowed?(issue) && selected_bootstrap_start?(issue, state) do
      do_admitted_dispatch_issue(state, issue, attempt, preferred_worker_host)
    else
      # A held retry retains its attempt and claim; it is not a worker failure.
      if is_integer(attempt) or MapSet.member?(state.claimed, issue.id) do
        metadata =
          Map.merge(
            %{
              identifier: issue.identifier,
              issue_url: issue.url,
              worker_host: preferred_worker_host
            },
            retry_metadata
          )

        schedule_issue_retry(state, issue.id, attempt, Map.put(metadata, :error, "operator admission hold"))
      else
        state
      end
    end
  end

  defp admission_policy do
    # Do not authorize against WorkflowStore's last-known-good fallback.
    with {:ok, settings} <- Config.fresh_settings() do
      AdmissionPolicy.validate(settings.agent.admission_allowlist)
    else
      _ -> {:error, :invalid_admission_config}
    end
  end

  defp admission_allowed?(issue), do: AdmissionPolicy.allowed?(admission_policy(), issue)

  defp do_admitted_dispatch_issue(%State{} = state, issue, attempt, preferred_worker_host) do
    recipient = self()

    case select_worker_host(state, preferred_worker_host) do
      :no_worker_capacity ->
        Logger.debug("No SSH worker slots available for #{issue_context(issue)} preferred_worker_host=#{inspect(preferred_worker_host)}")

        state

      worker_host ->
        case prepare_durable_attempt(issue) do
          {:ok, context} ->
            spawn_issue_on_worker_host(state, issue, attempt, recipient, worker_host, context)

          {:pending_admission, pending} ->
            defer_attempt_outcome(
              state,
              issue.id,
              %{issue: issue, identifier: issue.identifier, worker_host: worker_host, retry_attempt: attempt, failure_context: %{record: pending.record, authority: pending.authority}},
              pending
            )

          {:deferred, _binding} ->
            if is_integer(attempt) or MapSet.member?(state.claimed, issue.id) do
              schedule_issue_retry(state, issue.id, attempt, %{
                identifier: issue.identifier,
                issue_url: issue.url,
                worker_host: worker_host
              })
            else
              state
            end

          {:error, context} ->
            block_issue_from_entry(
              state,
              issue.id,
              %{issue: issue, identifier: issue.identifier, failure_context: context},
              "durable failure hold"
            )
        end
    end
  end

  defp spawn_issue_on_worker_host(
         %State{} = state,
         issue,
         attempt,
         recipient,
         worker_host,
         context
       ) do
    case Task.Supervisor.start_child(state.task_supervisor, fn ->
           AgentRunner.run(issue, recipient,
             attempt: attempt,
             worker_host: worker_host,
             durable_failure_enabled: not is_nil(context)
           )
         end) do
      {:ok, pid} ->
        ref = Process.monitor(pid)

        Logger.info("Dispatching issue to agent: #{issue_context(issue)} pid=#{inspect(pid)} attempt=#{inspect(attempt)} worker_host=#{worker_host || "local"}")

        running =
          Map.put(state.running, issue.id, %{
            pid: pid,
            failure_context: context,
            native_claim_id: Base.encode16(:crypto.strong_rand_bytes(16), case: :lower),
            ref: ref,
            identifier: issue.identifier,
            issue: issue,
            worker_host: worker_host,
            workspace_path: nil,
            session_id: nil,
            last_codex_message: nil,
            last_codex_timestamp: nil,
            last_codex_event: nil,
            codex_app_server_pid: nil,
            codex_input_tokens: 0,
            codex_output_tokens: 0,
            codex_total_tokens: 0,
            codex_last_reported_input_tokens: 0,
            codex_last_reported_output_tokens: 0,
            codex_last_reported_total_tokens: 0,
            turn_count: 0,
            retry_attempt: normalize_retry_attempt(attempt),
            started_at: DateTime.utc_now()
          })

        %{
          state
          | running: running,
            claimed: MapSet.put(state.claimed, issue.id),
            retry_attempts: Map.delete(state.retry_attempts, issue.id)
        }

      {:error, reason} ->
        Logger.error("Unable to spawn agent for #{issue_context(issue)}: #{inspect(if(context, do: :durable_failure, else: reason))}")

        next_attempt = if is_integer(attempt), do: attempt + 1, else: nil

        case persist_attempt_outcome(
               %{issue: issue, failure_context: context},
               {:worker_spawn, reason},
               false
             ) do
          {:ok, _verified} ->
            schedule_issue_retry(state, issue.id, next_attempt, %{
              identifier: issue.identifier,
              issue_url: issue.url,
              error: "failed to spawn agent: #{inspect(if(context, do: :durable_failure, else: reason))}",
              worker_host: worker_host
            })

          {:deferred, pending} ->
            defer_attempt_outcome(state, issue.id, %{issue: issue, identifier: issue.identifier, failure_context: context, worker_host: worker_host, retry_attempt: attempt}, pending)

          {:error, _} ->
            block_issue_from_entry(
              state,
              issue.id,
              %{issue: issue, identifier: issue.identifier, failure_context: context},
              "durable failure hold"
            )
        end
    end
  end

  defp revalidate_issue_for_dispatch(%Issue{id: issue_id}, issue_fetcher, terminal_states)
       when is_binary(issue_id) and is_function(issue_fetcher, 1) do
    case issue_fetcher.([issue_id]) do
      {:ok, [%Issue{} = refreshed_issue | _]} ->
        if retry_candidate_issue?(refreshed_issue, terminal_states) do
          {:ok, refreshed_issue}
        else
          {:skip, refreshed_issue}
        end

      {:ok, []} ->
        {:skip, :missing}

      {:error, reason} ->
        {:error, reason}
    end
  end

  defp revalidate_issue_for_dispatch(issue, _issue_fetcher, _terminal_states), do: {:ok, issue}

  defp complete_issue(%State{} = state, issue_id) do
    %{
      state
      | completed: MapSet.put(state.completed, issue_id),
        retry_attempts: Map.delete(state.retry_attempts, issue_id)
    }
  end

  defp schedule_issue_retry(%State{} = state, issue_id, attempt, metadata)
       when is_binary(issue_id) and is_map(metadata) do
    previous_retry = Map.get(state.retry_attempts, issue_id, %{attempt: 0})
    next_attempt = if is_integer(attempt), do: attempt, else: previous_retry.attempt + 1
    delay_ms = retry_delay(next_attempt, metadata)
    old_timer = Map.get(previous_retry, :timer_ref)
    retry_token = make_ref()
    due_at_ms = System.monotonic_time(:millisecond) + delay_ms
    identifier = pick_retry_identifier(issue_id, previous_retry, metadata)
    issue_url = pick_retry_issue_url(previous_retry, metadata)
    error = pick_retry_error(previous_retry, metadata)
    worker_host = pick_retry_worker_host(previous_retry, metadata)
    workspace_path = pick_retry_workspace_path(previous_retry, metadata)

    if is_reference(old_timer) do
      Process.cancel_timer(old_timer)
    end

    timer_ref = Process.send_after(self(), {:retry_issue, issue_id, retry_token}, delay_ms)

    error_suffix = if is_binary(error), do: " error=#{error}", else: ""

    Logger.warning("Retrying issue_id=#{issue_id} issue_identifier=#{identifier} in #{delay_ms}ms (attempt #{next_attempt})#{error_suffix}")

    %{
      state
      | retry_attempts:
          Map.put(state.retry_attempts, issue_id, %{
            attempt: next_attempt,
            timer_ref: timer_ref,
            retry_token: retry_token,
            due_at_ms: due_at_ms,
            identifier: identifier,
            issue_url: issue_url,
            error: error,
            worker_host: worker_host,
            workspace_path: workspace_path
          })
    }
  end

  defp pop_retry_attempt_state(%State{} = state, issue_id, retry_token)
       when is_reference(retry_token) do
    case Map.get(state.retry_attempts, issue_id) do
      %{attempt: attempt, retry_token: ^retry_token} = retry_entry ->
        metadata = %{
          identifier: Map.get(retry_entry, :identifier),
          issue_url: Map.get(retry_entry, :issue_url),
          error: Map.get(retry_entry, :error),
          worker_host: Map.get(retry_entry, :worker_host),
          workspace_path: Map.get(retry_entry, :workspace_path)
        }

        {:ok, attempt, metadata, %{state | retry_attempts: Map.delete(state.retry_attempts, issue_id)}}

      _ ->
        :missing
    end
  end

  defp handle_retry_issue(%State{} = state, issue_id, attempt, metadata) do
    case Tracker.fetch_issues_by_ids([issue_id]) do
      {:ok, issues} ->
        issues
        |> find_issue_by_id(issue_id)
        |> handle_retry_issue_lookup(state, issue_id, attempt, metadata)

      {:error, {:linear_api_request, :linear_rate_limit_backoff}} ->
        {:noreply, schedule_issue_retry(state, issue_id, attempt, metadata)}

      {:error, reason} ->
        Logger.warning("Retry poll failed for issue_id=#{issue_id} issue_identifier=#{metadata[:identifier] || issue_id}: #{inspect(reason)}")

        {:noreply,
         schedule_issue_retry(
           state,
           issue_id,
           attempt + 1,
           Map.merge(metadata, %{error: "retry poll failed: #{inspect(reason)}"})
         )}
    end
  end

  defp handle_retry_issue_lookup(%Issue{} = issue, state, issue_id, attempt, metadata) do
    terminal_states = terminal_state_set()

    cond do
      terminal_issue_state?(issue.state, terminal_states) ->
        Logger.info("Issue state is terminal: issue_id=#{issue_id} issue_identifier=#{issue.identifier} state=#{issue.state}; removing associated workspace")

        cleanup_issue_workspace(issue, metadata)
        {:noreply, release_issue_claim(state, issue_id)}

      retry_candidate_issue?(issue, terminal_states) ->
        handle_active_retry(state, issue, attempt, metadata)

      true ->
        Logger.debug("Issue left active states, removing claim issue_id=#{issue_id} issue_identifier=#{issue.identifier}")

        {:noreply, release_issue_claim(state, issue_id)}
    end
  end

  defp handle_retry_issue_lookup(nil, state, issue_id, _attempt, _metadata) do
    Logger.debug("Issue no longer visible, removing claim issue_id=#{issue_id}")
    {:noreply, release_issue_claim(state, issue_id)}
  end

  defp cleanup_issue_workspace(identifier, worker_host \\ nil)

  defp cleanup_issue_workspace(issue_or_identifier, metadata) when is_map(metadata) do
    case Map.get(metadata, :workspace_path) do
      workspace_path when is_binary(workspace_path) and workspace_path != "" ->
        Workspace.remove_recorded(workspace_path, Map.get(metadata, :worker_host))

      _ ->
        cleanup_issue_workspace(issue_or_identifier, Map.get(metadata, :worker_host))
    end
  end

  defp cleanup_issue_workspace(%Issue{} = issue, worker_host) do
    Workspace.remove_issue_workspaces(issue, worker_host)
  end

  defp cleanup_issue_workspace(identifier, worker_host) when is_binary(identifier) do
    Workspace.remove_issue_workspaces(identifier, worker_host)
  end

  defp cleanup_issue_workspace(_issue_or_identifier, _worker_host), do: :ok

  defp run_terminal_workspace_cleanup do
    case Tracker.fetch_issues_by_states(Config.settings!().tracker.terminal_states) do
      {:ok, issues} ->
        issues
        |> Enum.each(fn
          %Issue{} = issue ->
            cleanup_issue_workspace(issue)

          _ ->
            :ok
        end)

      {:error, reason} ->
        Logger.warning("Skipping startup terminal workspace cleanup; failed to fetch terminal issues: #{inspect(reason)}")
    end
  end

  defp notify_dashboard do
    StatusDashboard.notify_update()
  end

  defp handle_active_retry(state, issue, attempt, metadata) do
    if retry_candidate_issue?(issue, terminal_state_set()) and
         dispatch_slots_available?(issue, state) and
         worker_slots_available?(state, metadata[:worker_host]) do
      case refresh_issue_for_dispatch(issue) do
        {:ok, %Issue{} = refreshed_issue} ->
          {:noreply, do_dispatch_issue(state, refreshed_issue, attempt, metadata[:worker_host], metadata)}

        {:skip, :missing} ->
          {:noreply, release_issue_claim(state, issue.id)}

        {:skip, %Issue{} = refreshed_issue} ->
          handle_retry_issue_lookup(refreshed_issue, state, issue.id, attempt, metadata)

        {:error, {:linear_api_request, :linear_rate_limit_backoff}} ->
          {:noreply, schedule_issue_retry(state, issue.id, attempt, metadata)}

        {:error, reason} ->
          {:noreply,
           schedule_issue_retry(
             state,
             issue.id,
             attempt + 1,
             Map.merge(metadata, %{
               identifier: issue.identifier,
               error: "retry dispatch refresh failed: #{inspect(reason)}"
             })
           )}
      end
    else
      if admission_allowed?(issue) do
        Logger.debug("No available slots for retrying #{issue_context(issue)}; retrying again")

        {:noreply,
         schedule_issue_retry(
           state,
           issue.id,
           attempt + 1,
           Map.merge(metadata, %{
             identifier: issue.identifier,
             error: "no available orchestrator slots"
           })
         )}
      else
        # Capacity must not advance a retry that admission still holds.
        {:noreply, schedule_issue_retry(state, issue.id, attempt, metadata)}
      end
    end
  end

  defp release_issue_claim(%State{} = state, issue_id) do
    %{
      state
      | claimed: MapSet.delete(state.claimed, issue_id),
        blocked: Map.delete(state.blocked, issue_id),
        retry_attempts: Map.delete(state.retry_attempts, issue_id)
    }
  end

  defp retry_delay(attempt, metadata)
       when is_integer(attempt) and attempt > 0 and is_map(metadata) do
    if metadata[:delay_type] == :continuation and attempt == 1 do
      @continuation_retry_delay_ms
    else
      failure_retry_delay(attempt)
    end
  end

  defp failure_retry_delay(attempt) do
    max_delay_power = min(attempt - 1, 10)

    min(
      @failure_retry_base_ms * (1 <<< max_delay_power),
      Config.settings!().agent.max_retry_backoff_ms
    )
  end

  defp normalize_retry_attempt(attempt) when is_integer(attempt) and attempt > 0, do: attempt
  defp normalize_retry_attempt(_attempt), do: 0

  defp next_retry_attempt_from_running(running_entry) do
    case Map.get(running_entry, :retry_attempt) do
      attempt when is_integer(attempt) and attempt > 0 -> attempt + 1
      _ -> nil
    end
  end

  defp pick_retry_identifier(issue_id, previous_retry, metadata) do
    metadata[:identifier] || Map.get(previous_retry, :identifier) || issue_id
  end

  defp pick_retry_issue_url(previous_retry, metadata) do
    metadata[:issue_url] || Map.get(previous_retry, :issue_url)
  end

  defp pick_retry_error(previous_retry, metadata) do
    metadata[:error] || Map.get(previous_retry, :error)
  end

  defp pick_retry_worker_host(previous_retry, metadata) do
    metadata[:worker_host] || Map.get(previous_retry, :worker_host)
  end

  defp pick_retry_workspace_path(previous_retry, metadata) do
    metadata[:workspace_path] || Map.get(previous_retry, :workspace_path)
  end

  defp maybe_put_runtime_value(running_entry, _key, nil), do: running_entry

  defp maybe_put_runtime_value(running_entry, key, value) when is_map(running_entry) do
    Map.put(running_entry, key, value)
  end

  defp select_worker_host(%State{} = state, preferred_worker_host) do
    case Config.settings!().worker.ssh_hosts do
      [] ->
        nil

      hosts ->
        available_hosts = Enum.filter(hosts, &worker_host_slots_available?(state, &1))

        cond do
          available_hosts == [] ->
            :no_worker_capacity

          preferred_worker_host_available?(preferred_worker_host, available_hosts) ->
            preferred_worker_host

          true ->
            least_loaded_worker_host(state, available_hosts)
        end
    end
  end

  defp preferred_worker_host_available?(preferred_worker_host, hosts)
       when is_binary(preferred_worker_host) and is_list(hosts) do
    preferred_worker_host != "" and preferred_worker_host in hosts
  end

  defp preferred_worker_host_available?(_preferred_worker_host, _hosts), do: false

  defp least_loaded_worker_host(%State{} = state, hosts) when is_list(hosts) do
    hosts
    |> Enum.with_index()
    |> Enum.min_by(fn {host, index} ->
      {running_worker_host_count(state.running, host), index}
    end)
    |> elem(0)
  end

  defp running_worker_host_count(running, worker_host)
       when is_map(running) and is_binary(worker_host) do
    Enum.count(running, fn
      {_issue_id, %{worker_host: ^worker_host}} -> true
      _ -> false
    end)
  end

  defp worker_slots_available?(%State{} = state) do
    select_worker_host(state, nil) != :no_worker_capacity
  end

  defp worker_slots_available?(%State{} = state, preferred_worker_host) do
    select_worker_host(state, preferred_worker_host) != :no_worker_capacity
  end

  defp worker_host_slots_available?(%State{} = state, worker_host) when is_binary(worker_host) do
    case Config.settings!().worker.max_concurrent_agents_per_host do
      limit when is_integer(limit) and limit > 0 ->
        running_worker_host_count(state.running, worker_host) < limit

      _ ->
        true
    end
  end

  defp find_issue_by_id(issues, issue_id) when is_binary(issue_id) do
    Enum.find(issues, fn
      %Issue{id: ^issue_id} ->
        true

      _ ->
        false
    end)
  end

  defp find_issue_id_for_ref(running, ref) do
    running
    |> Enum.find_value(fn {issue_id, %{ref: running_ref}} ->
      if running_ref == ref, do: issue_id
    end)
  end

  defp running_entry_session_id(%{session_id: session_id}) when is_binary(session_id),
    do: session_id

  defp running_entry_session_id(_running_entry), do: "n/a"

  defp issue_context(%Issue{id: issue_id, identifier: identifier}) do
    "issue_id=#{issue_id} issue_identifier=#{identifier}"
  end

  defp available_slots(%State{} = state) do
    max(
      (state.max_concurrent_agents || Config.settings!().agent.max_concurrent_agents) -
        map_size(state.running),
      0
    )
  end

  @spec request_refresh() :: map() | :unavailable
  def request_refresh do
    request_refresh(__MODULE__)
  end

  @spec request_refresh(GenServer.server()) :: map() | :unavailable
  def request_refresh(server) do
    if Process.whereis(server) do
      GenServer.call(server, :request_refresh)
    else
      :unavailable
    end
  end

  @spec snapshot() :: map() | :timeout | :unavailable
  def snapshot, do: snapshot(__MODULE__, 15_000)

  @spec snapshot(GenServer.server(), timeout()) :: map() | :timeout | :unavailable
  def snapshot(server, timeout) do
    if Process.whereis(server) do
      try do
        GenServer.call(server, :snapshot, timeout)
      catch
        :exit, {:timeout, _} -> :timeout
        :exit, _ -> :unavailable
      end
    else
      :unavailable
    end
  end

  @impl true
  def handle_call(:snapshot, _from, state) do
    state = refresh_runtime_config(state)
    now = DateTime.utc_now()
    now_ms = System.monotonic_time(:millisecond)

    running =
      state.running
      |> Enum.map(fn {issue_id, metadata} ->
        %{
          issue_id: issue_id,
          identifier: metadata.identifier,
          issue_url: metadata.issue.url,
          state: metadata.issue.state,
          worker_host: Map.get(metadata, :worker_host),
          workspace_path: Map.get(metadata, :workspace_path),
          session_id: metadata.session_id,
          codex_app_server_pid: metadata.codex_app_server_pid,
          codex_input_tokens: metadata.codex_input_tokens,
          codex_output_tokens: metadata.codex_output_tokens,
          codex_total_tokens: metadata.codex_total_tokens,
          turn_count: Map.get(metadata, :turn_count, 0),
          started_at: metadata.started_at,
          last_codex_timestamp: metadata.last_codex_timestamp,
          last_codex_message: metadata.last_codex_message,
          last_codex_event: metadata.last_codex_event,
          runtime_seconds: running_seconds(metadata.started_at, now)
        }
      end)

    retrying =
      state.retry_attempts
      |> Enum.map(fn {issue_id, %{attempt: attempt, due_at_ms: due_at_ms} = retry} ->
        %{
          issue_id: issue_id,
          attempt: attempt,
          due_in_ms: max(0, due_at_ms - now_ms),
          identifier: Map.get(retry, :identifier),
          issue_url: Map.get(retry, :issue_url),
          error: Map.get(retry, :error),
          worker_host: Map.get(retry, :worker_host),
          workspace_path: Map.get(retry, :workspace_path)
        }
      end)

    blocked =
      state.blocked
      |> Enum.map(fn {issue_id, metadata} ->
        %{
          issue_id: issue_id,
          identifier: Map.get(metadata, :identifier),
          issue_url: blocked_issue_url(metadata),
          state: blocked_issue_state(metadata),
          worker_host: Map.get(metadata, :worker_host),
          workspace_path: Map.get(metadata, :workspace_path),
          session_id: Map.get(metadata, :session_id),
          error: Map.get(metadata, :error),
          blocked_at: Map.get(metadata, :blocked_at),
          last_codex_timestamp: Map.get(metadata, :last_codex_timestamp),
          last_codex_message: Map.get(metadata, :last_codex_message),
          last_codex_event: Map.get(metadata, :last_codex_event)
        }
      end)

    {:reply,
     %{
       admission: AdmissionPolicy.summary(admission_policy()),
       running: running,
       retrying: retrying,
       blocked: blocked,
       codex_totals: state.codex_totals,
       rate_limits: Map.get(state, :codex_rate_limits),
       polling: %{
         checking?: state.poll_check_in_progress == true,
         next_poll_in_ms: next_poll_in_ms(state.next_poll_due_at_ms, now_ms),
         poll_interval_ms: state.poll_interval_ms
       }
     }, state}
  end

  def handle_call(:request_refresh, _from, state) do
    now_ms = System.monotonic_time(:millisecond)
    already_due? = is_integer(state.next_poll_due_at_ms) and state.next_poll_due_at_ms <= now_ms
    coalesced = state.poll_check_in_progress == true or already_due?
    state = if coalesced, do: state, else: schedule_tick(state, 0)

    {:reply,
     %{
       queued: true,
       coalesced: coalesced,
       requested_at: DateTime.utc_now(),
       operations: ["poll", "reconcile"]
     }, state}
  end

  defp blocked_issue_state(%{issue: %Issue{state: state}}), do: state
  defp blocked_issue_state(_metadata), do: nil

  defp blocked_issue_url(%{issue: %Issue{url: url}}), do: url
  defp blocked_issue_url(_metadata), do: nil

  defp integrate_codex_update(running_entry, %{event: event, timestamp: timestamp} = update) do
    token_delta = extract_token_delta(running_entry, update)
    codex_input_tokens = Map.get(running_entry, :codex_input_tokens, 0)
    codex_output_tokens = Map.get(running_entry, :codex_output_tokens, 0)
    codex_total_tokens = Map.get(running_entry, :codex_total_tokens, 0)
    codex_app_server_pid = Map.get(running_entry, :codex_app_server_pid)
    last_reported_input = Map.get(running_entry, :codex_last_reported_input_tokens, 0)
    last_reported_output = Map.get(running_entry, :codex_last_reported_output_tokens, 0)
    last_reported_total = Map.get(running_entry, :codex_last_reported_total_tokens, 0)
    turn_count = Map.get(running_entry, :turn_count, 0)

    {
      Map.merge(running_entry, %{
        last_codex_timestamp: timestamp,
        last_codex_message: summarize_codex_update(update),
        session_id: session_id_for_update(running_entry.session_id, update),
        last_codex_event: event,
        codex_app_server_pid: codex_app_server_pid_for_update(codex_app_server_pid, update),
        codex_input_tokens: codex_input_tokens + token_delta.input_tokens,
        codex_output_tokens: codex_output_tokens + token_delta.output_tokens,
        codex_total_tokens: codex_total_tokens + token_delta.total_tokens,
        codex_last_reported_input_tokens: max(last_reported_input, token_delta.input_reported),
        codex_last_reported_output_tokens: max(last_reported_output, token_delta.output_reported),
        codex_last_reported_total_tokens: max(last_reported_total, token_delta.total_reported),
        turn_count: turn_count_for_update(turn_count, running_entry.session_id, update)
      }),
      token_delta
    }
  end

  defp codex_app_server_pid_for_update(_existing, %{codex_app_server_pid: pid})
       when is_binary(pid),
       do: pid

  defp codex_app_server_pid_for_update(_existing, %{codex_app_server_pid: pid})
       when is_integer(pid),
       do: Integer.to_string(pid)

  defp codex_app_server_pid_for_update(_existing, %{codex_app_server_pid: pid}) when is_list(pid),
    do: to_string(pid)

  defp codex_app_server_pid_for_update(existing, _update), do: existing

  defp session_id_for_update(_existing, %{session_id: session_id}) when is_binary(session_id),
    do: session_id

  defp session_id_for_update(existing, _update), do: existing

  defp turn_count_for_update(existing_count, existing_session_id, %{
         event: :session_started,
         session_id: session_id
       })
       when is_integer(existing_count) and is_binary(session_id) do
    if session_id == existing_session_id do
      existing_count
    else
      existing_count + 1
    end
  end

  defp turn_count_for_update(existing_count, _existing_session_id, _update)
       when is_integer(existing_count),
       do: existing_count

  defp turn_count_for_update(_existing_count, _existing_session_id, _update), do: 0

  defp summarize_codex_update(update) do
    %{
      event: update[:event],
      message: update[:payload] || update[:raw],
      timestamp: update[:timestamp]
    }
  end

  defp schedule_tick(%State{} = state, delay_ms) when is_integer(delay_ms) and delay_ms >= 0 do
    if is_reference(state.tick_timer_ref) do
      Process.cancel_timer(state.tick_timer_ref)
    end

    tick_token = make_ref()
    timer_ref = Process.send_after(self(), {:tick, tick_token}, delay_ms)

    %{
      state
      | tick_timer_ref: timer_ref,
        tick_token: tick_token,
        next_poll_due_at_ms: System.monotonic_time(:millisecond) + delay_ms
    }
  end

  defp schedule_poll_cycle_start do
    :timer.send_after(@poll_transition_render_delay_ms, self(), :run_poll_cycle)
    :ok
  end

  defp next_poll_in_ms(nil, _now_ms), do: nil

  defp next_poll_in_ms(next_poll_due_at_ms, now_ms) when is_integer(next_poll_due_at_ms) do
    max(0, next_poll_due_at_ms - now_ms)
  end

  defp pop_running_entry(state, issue_id) do
    {Map.get(state.running, issue_id), %{state | running: Map.delete(state.running, issue_id)}}
  end

  defp record_session_completion_totals(state, running_entry) when is_map(running_entry) do
    runtime_seconds = running_seconds(running_entry.started_at, DateTime.utc_now())

    codex_totals =
      apply_token_delta(
        state.codex_totals,
        %{
          input_tokens: 0,
          output_tokens: 0,
          total_tokens: 0,
          seconds_running: runtime_seconds
        }
      )

    %{state | codex_totals: codex_totals}
  end

  defp record_session_completion_totals(state, _running_entry), do: state

  defp refresh_runtime_config(%State{} = state) do
    config = Config.settings!()

    %{
      state
      | poll_interval_ms: config.polling.interval_ms,
        max_concurrent_agents: config.agent.max_concurrent_agents
    }
  end

  defp retry_candidate_issue?(%Issue{} = issue, terminal_states) do
    candidate_issue?(issue, active_state_set(), terminal_states)
  end

  defp dispatch_slots_available?(%Issue{} = issue, %State{} = state) do
    available_slots(state) > 0 and state_slots_available?(issue, state.running)
  end

  defp apply_codex_token_delta(
         %{codex_totals: codex_totals} = state,
         %{input_tokens: input, output_tokens: output, total_tokens: total} = token_delta
       )
       when is_integer(input) and is_integer(output) and is_integer(total) do
    %{state | codex_totals: apply_token_delta(codex_totals, token_delta)}
  end

  defp apply_codex_token_delta(state, _token_delta), do: state

  defp apply_codex_rate_limits(%State{} = state, update) when is_map(update) do
    case extract_rate_limits(update) do
      %{} = rate_limits ->
        %{state | codex_rate_limits: rate_limits}

      _ ->
        state
    end
  end

  defp apply_codex_rate_limits(state, _update), do: state

  defp apply_token_delta(codex_totals, token_delta) do
    input_tokens = Map.get(codex_totals, :input_tokens, 0) + token_delta.input_tokens
    output_tokens = Map.get(codex_totals, :output_tokens, 0) + token_delta.output_tokens
    total_tokens = Map.get(codex_totals, :total_tokens, 0) + token_delta.total_tokens

    seconds_running =
      Map.get(codex_totals, :seconds_running, 0) + Map.get(token_delta, :seconds_running, 0)

    %{
      input_tokens: max(0, input_tokens),
      output_tokens: max(0, output_tokens),
      total_tokens: max(0, total_tokens),
      seconds_running: max(0, seconds_running)
    }
  end

  defp extract_token_delta(running_entry, %{event: _, timestamp: _} = update) do
    running_entry = running_entry || %{}
    usage = extract_token_usage(update)

    {
      compute_token_delta(
        running_entry,
        :input,
        usage,
        :codex_last_reported_input_tokens
      ),
      compute_token_delta(
        running_entry,
        :output,
        usage,
        :codex_last_reported_output_tokens
      ),
      compute_token_delta(
        running_entry,
        :total,
        usage,
        :codex_last_reported_total_tokens
      )
    }
    |> Tuple.to_list()
    |> then(fn [input, output, total] ->
      %{
        input_tokens: input.delta,
        output_tokens: output.delta,
        total_tokens: total.delta,
        input_reported: input.reported,
        output_reported: output.reported,
        total_reported: total.reported
      }
    end)
  end

  defp compute_token_delta(running_entry, token_key, usage, reported_key) do
    next_total = get_token_usage(usage, token_key)
    prev_reported = Map.get(running_entry, reported_key, 0)

    delta =
      if is_integer(next_total) and next_total >= prev_reported do
        next_total - prev_reported
      else
        0
      end

    %{
      delta: max(delta, 0),
      reported: if(is_integer(next_total), do: next_total, else: prev_reported)
    }
  end

  defp extract_token_usage(update) do
    payloads = [
      update[:usage],
      Map.get(update, "usage"),
      Map.get(update, :usage),
      update[:payload],
      Map.get(update, "payload"),
      update
    ]

    Enum.find_value(payloads, &absolute_token_usage_from_payload/1) ||
      Enum.find_value(payloads, &turn_completed_usage_from_payload/1) ||
      %{}
  end

  defp extract_rate_limits(update) do
    rate_limits_from_payload(update[:rate_limits]) ||
      rate_limits_from_payload(Map.get(update, "rate_limits")) ||
      rate_limits_from_payload(Map.get(update, :rate_limits)) ||
      rate_limits_from_payload(update[:payload]) ||
      rate_limits_from_payload(Map.get(update, "payload")) ||
      rate_limits_from_payload(update)
  end

  defp absolute_token_usage_from_payload(payload) when is_map(payload) do
    absolute_paths = [
      ["params", "msg", "payload", "info", "total_token_usage"],
      [:params, :msg, :payload, :info, :total_token_usage],
      ["params", "msg", "info", "total_token_usage"],
      [:params, :msg, :info, :total_token_usage],
      ["params", "tokenUsage", "total"],
      [:params, :tokenUsage, :total],
      ["tokenUsage", "total"],
      [:tokenUsage, :total]
    ]

    explicit_map_at_paths(payload, absolute_paths)
  end

  defp absolute_token_usage_from_payload(_payload), do: nil

  defp turn_completed_usage_from_payload(payload) when is_map(payload) do
    method = Map.get(payload, "method") || Map.get(payload, :method)

    if method in ["turn/completed", :turn_completed] do
      direct =
        Map.get(payload, "usage") ||
          Map.get(payload, :usage) ||
          map_at_path(payload, ["params", "usage"]) ||
          map_at_path(payload, [:params, :usage])

      if is_map(direct) and integer_token_map?(direct), do: direct
    end
  end

  defp turn_completed_usage_from_payload(_payload), do: nil

  defp rate_limits_from_payload(payload) when is_map(payload) do
    direct = Map.get(payload, "rate_limits") || Map.get(payload, :rate_limits)

    cond do
      rate_limits_map?(direct) ->
        direct

      rate_limits_map?(payload) ->
        payload

      true ->
        rate_limit_payloads(payload)
    end
  end

  defp rate_limits_from_payload(payload) when is_list(payload) do
    rate_limit_payloads(payload)
  end

  defp rate_limits_from_payload(_payload), do: nil

  defp rate_limit_payloads(payload) when is_map(payload) do
    Map.values(payload)
    |> Enum.reduce_while(nil, fn
      value, nil ->
        case rate_limits_from_payload(value) do
          nil -> {:cont, nil}
          rate_limits -> {:halt, rate_limits}
        end

      _value, result ->
        {:halt, result}
    end)
  end

  defp rate_limit_payloads(payload) when is_list(payload) do
    payload
    |> Enum.reduce_while(nil, fn
      value, nil ->
        case rate_limits_from_payload(value) do
          nil -> {:cont, nil}
          rate_limits -> {:halt, rate_limits}
        end

      _value, result ->
        {:halt, result}
    end)
  end

  defp rate_limits_map?(payload) when is_map(payload) do
    limit_id =
      Map.get(payload, "limit_id") ||
        Map.get(payload, :limit_id) ||
        Map.get(payload, "limit_name") ||
        Map.get(payload, :limit_name)

    has_buckets =
      Enum.any?(
        ["primary", :primary, "secondary", :secondary, "credits", :credits],
        &Map.has_key?(payload, &1)
      )

    !is_nil(limit_id) and has_buckets
  end

  defp rate_limits_map?(_payload), do: false

  defp explicit_map_at_paths(payload, paths) when is_map(payload) and is_list(paths) do
    Enum.find_value(paths, fn path ->
      value = map_at_path(payload, path)

      if is_map(value) and integer_token_map?(value), do: value
    end)
  end

  defp explicit_map_at_paths(_payload, _paths), do: nil

  defp map_at_path(payload, path) when is_map(payload) and is_list(path) do
    Enum.reduce_while(path, payload, fn key, acc ->
      if is_map(acc) and Map.has_key?(acc, key) do
        {:cont, Map.get(acc, key)}
      else
        {:halt, nil}
      end
    end)
  end

  defp map_at_path(_payload, _path), do: nil

  defp integer_token_map?(payload) do
    token_fields = [
      :input_tokens,
      :output_tokens,
      :total_tokens,
      :prompt_tokens,
      :completion_tokens,
      :inputTokens,
      :outputTokens,
      :totalTokens,
      :promptTokens,
      :completionTokens,
      "input_tokens",
      "output_tokens",
      "total_tokens",
      "prompt_tokens",
      "completion_tokens",
      "inputTokens",
      "outputTokens",
      "totalTokens",
      "promptTokens",
      "completionTokens"
    ]

    token_fields
    |> Enum.any?(fn field ->
      value = payload_get(payload, field)
      !is_nil(integer_like(value))
    end)
  end

  defp get_token_usage(usage, :input),
    do:
      payload_get(usage, [
        "input_tokens",
        "prompt_tokens",
        :input_tokens,
        :prompt_tokens,
        :input,
        "promptTokens",
        :promptTokens,
        "inputTokens",
        :inputTokens
      ])

  defp get_token_usage(usage, :output),
    do:
      payload_get(usage, [
        "output_tokens",
        "completion_tokens",
        :output_tokens,
        :completion_tokens,
        :output,
        :completion,
        "outputTokens",
        :outputTokens,
        "completionTokens",
        :completionTokens
      ])

  defp get_token_usage(usage, :total),
    do:
      payload_get(usage, [
        "total_tokens",
        "total",
        :total_tokens,
        :total,
        "totalTokens",
        :totalTokens
      ])

  defp payload_get(payload, fields) when is_list(fields) do
    Enum.find_value(fields, fn field -> map_integer_value(payload, field) end)
  end

  defp payload_get(payload, field), do: map_integer_value(payload, field)

  defp map_integer_value(payload, field) do
    if is_map(payload) do
      value = Map.get(payload, field)
      integer_like(value)
    else
      nil
    end
  end

  defp running_seconds(%DateTime{} = started_at, %DateTime{} = now) do
    max(0, DateTime.diff(now, started_at, :second))
  end

  defp running_seconds(_started_at, _now), do: 0

  defp integer_like(value) when is_integer(value) and value >= 0, do: value

  defp integer_like(value) when is_binary(value) do
    case Integer.parse(String.trim(value)) do
      {num, _} when num >= 0 -> num
      _ -> nil
    end
  end

  defp integer_like(_value), do: nil
end

defmodule SymphonyElixir.ExistingLauncherPlan do
  @moduledoc "Current issued plan for the selected existing-launcher bootstrap."
  @producer "32f25387-085c-43f2-99ad-dba4ff28692c"
  @review "73eaf815-7a67-4d60-8ebf-5b6545f75d16"

  @spec resolve(map(), String.t()) :: {:ok, map()} | {:error, term()}
  def resolve(%{id: id, native_owner_pid: owner}, generation) when is_pid(owner) do
    SymphonyElixir.Orchestrator.native_job_plan(id, generation, owner)
  end
  def resolve(_, _), do: {:error, :actual_worker_owner_unsupplied}

  @spec current_template(map(), map()) :: {:ok, map()} | {:error, term()}
  def current_template(config, issue) do
    with {:ok, issued} <- current_issued_template(config, issue),
         {:ok, phase_bytes} <- File.read(config.phase_path),
         true <- digest(phase_bytes) == config.phase_sha256,
         {:ok, phase} <- Jason.decode(phase_bytes),
         {:ok, frozen} <- SymphonyElixir.LinearCompletionProvider.freeze_receiver(issued, phase, issued["expires_epoch_ms"]) do
      {:ok, Map.put(issued, "frozen_receiver_binding", frozen)}
    else
      why -> {:error, {:actual_receiver_freeze_unconfirmed, why}}
    end
  rescue
    _ -> {:error, :actual_receiver_freeze_unreadable}
  end

  @spec current_issued_template(map(), map()) :: {:ok, map()} | {:error, term()}
  def current_issued_template(config, %{id: id} = issue) when id in [@producer, @review] do
    role = if id == @producer, do: "engineering", else: "review"
    with true <- role in issue.labels,
         {:ok, boot} <- File.read("/proc/sys/kernel/random/boot_id"),
         true <- String.trim(boot) == config.boot_id,
         {:ok, phase_bytes} <- File.read(config.phase_path),
         true <- digest(phase_bytes) == config.phase_sha256,
         {:ok, phase} <- Jason.decode(phase_bytes),
         {:ok, time_bytes} <- File.read(config.time_amendment_path),
         true <- digest(time_bytes) == config.time_amendment_sha256,
         {:ok, amendment} <- Jason.decode(time_bytes),
         true <- amendment["parent_phase_sha256"] == config.phase_sha256,
         true <- amendment["boot_id"] == config.boot_id && amendment["new_t0"] == false,
         true <- amendment["t0_utc"] == phase["t0_utc"] &&
                 amendment["t0_monotonic"] == phase["t0_monotonic"],
         true <- amendment["resource_or_owner_or_scope_expansion"] == false,
         {:ok, utc, _} <- DateTime.from_iso8601(amendment["effects_cutoff_utc"]),
         expires <- DateTime.to_unix(utc, :millisecond),
         true <- System.system_time(:millisecond) + 120_000 < expires,
         {:ok, uptime} <- File.read("/proc/uptime"),
         {kernel_seconds, _} <- Float.parse(uptime),
         {:ok, start_utc, _} <- DateTime.from_iso8601(phase["t0_utc"]),
         anchor_offset <- DateTime.to_unix(start_utc, :millisecond) / 1000 -
                            phase["t0_monotonic"],
         true <- abs(System.system_time(:millisecond) / 1000 -
                       kernel_seconds - anchor_offset) < 5,
         true <- kernel_seconds + 120 < amendment["effects_cutoff_monotonic"],
         template when is_map(template) <- config.plan_template,
         true <- template["phase_id"] == phase["identity"],
         true <- template["allocation_id"] == phase["allocation"],
         true <- template["cpu_max"] == "200000 100000" &&
                 template["memory_max"] == "2147483648" &&
                 template["swap_max"] == "536870912" &&
                 template["pids_max"] == "128",
         true <- is_map(template["frozen_receiver_binding"]),
         true <- template["phase_sha256"] == config.phase_sha256 do
      {:ok, Map.put(template, "expires_epoch_ms", expires)}
    else
      why -> {:error, {:issued_selected_plan_not_current, why}}
    end
  rescue
    _ -> {:error, :issued_selected_plan_unreadable}
  end
  def current_issued_template(_, _), do: {:error, :issue_not_in_selected_bootstrap}

  defp digest(bytes), do: :crypto.hash(:sha256, bytes) |> Base.encode16(case: :lower)
end
