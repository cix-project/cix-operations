defmodule SymphonyElixir.CompletionHandoff do
  @moduledoc "Finite native DOWN-to-existing-review integration; no worker creation."
  alias SymphonyElixir.{CompletionIntent, JobLifecycle}
  @producer "32f25387-085c-43f2-99ad-dba4ff28692c"
  @review "73eaf815-7a67-4d60-8ebf-5b6545f75d16"

  def after_down(issue_id, entry, claimed, services \\ Application.get_env(:symphony_elixir, :completion_handoff))
  def after_down(id, _, _, _) when id != @producer, do: :not_selected
  def after_down(_, _, _, nil), do: {:hold, :completion_provider_not_installed}
  def after_down(@producer, entry, claimed, services) do
    # Claimed comes from the actual orchestrator MapSet, never API counts.
    with false <- MapSet.member?(claimed, @review),
         %{generation: generation} = context <- Map.get(entry, :job_context),
         :ok <- JobLifecycle.close(context),
         {:ok, collected} <- JobLifecycle.collect(context),
         proof <- Map.put(collected, "task_down", true),
         context <- Map.put(context, :now_unix_ms, System.system_time(:millisecond)),
         true <- proof["complete_local_registry"] == true,
         false <- Map.get(proof, "unknown_external_effects", true),
         true <- proof["generation"] == generation && proof["os_reaped"] == true,
         {:ok, intent, directory} <- services.inputs.freeze(entry, context, proof),
         true <- intent["producer_issue_id"] == @producer && intent["review_issue_id"] == @review,
         true <- intent["producer_generation"] == generation,
         closed <- proof |> Map.put("task_down", true) |> Map.put("claim_id", context.binding.plan["claim_id"]),
         {:ok, lifecycle} <- SymphonyElixir.ReviewLifecycle.freeze_handoff(candidate(entry, context), closed,
           context.binding.plan["actor_id"]),
         true <- retain_frozen_lifecycle(services, lifecycle),
         {:ok, record} <- CompletionIntent.freeze(directory, intent, closed, %{"lifecycle" => lifecycle}) do
      case CompletionIntent.reconcile(directory, record,
             &provider_lookup(services.provider, &1), &provider_publish(services.provider, &1)) do
        {:received, key} -> {:received, key, record}
        why -> why
      end
    else
      why -> {:hold, {:handoff_input_stop_or_eligibility_unconfirmed, why}}
    end
  rescue
    error -> {:hold, {:handoff_component_failed, Exception.message(error)}}
  end



  defp retain_frozen_lifecycle(services, lifecycle) do
    journal = services.owner_journal
    case SymphonyElixir.ReceivingSnapshot.OwnerJournal.current_record(journal) do
      {:ok, ^lifecycle, _} -> true
      {:ok, _, _} -> {:hold, :existing_frozen_lifecycle_changed}
      {:hold, :owner_record_unavailable} ->
        SymphonyElixir.ReceivingSnapshot.OwnerJournal.compare_and_retain(journal, nil, lifecycle)
      hold -> hold
    end
  end

  @spec candidate(map(), map()) :: map()
  def candidate(_entry, context) do
    context.binding.config.plan_template["candidate"]
    |> Map.put("issue_id", @producer)
    |> Map.put("generation", context.generation)
    |> Map.put("claim_id", context.binding.plan["claim_id"])
    |> Map.put("author_identity", context.binding.plan["actor_id"])
    |> Map.put("criterion_sha256", context.frozen_receiver_binding["criterion_sha256"])
  end

  @spec finish_review_session(map(), map(), map()) :: :ok | {:error, term()}
  def finish_review_session(_session, _turn, %{id: id}) when id != @review, do: :ok
  def finish_review_session(session, turn, %{id: @review}) do
    context = JobLifecycle.context()
    with {:ok, record} <- SymphonyElixir.Orchestrator.completion_review_input(context.generation),
         {:ok, provider} <- SymphonyElixir.Codex.AppServer.bind_github_provider(session, "codex_apps", [:get_pr_info]),
         response <- SymphonyElixir.Codex.AppServer.github_provider_call(provider, :get_pr_info,
           %{"repository_full_name" => record["candidate"]["repository"],
             "pr_number" => record["candidate"]["pr_number"]}),
         true <- response["success"] == true,
         {:ok, observed} <- SymphonyElixir.Codex.AppServer.provider_data(response["provider_result"]),
         {:ok, auth} <- SymphonyElixir.Codex.AppServer.authenticated_review(session, turn, record),
         current <- record["candidate"]
           |> Map.put("head_sha", observed["head_sha"])
           |> Map.put("target_sha", observed["base_sha"]),
         :ok <- SymphonyElixir.Orchestrator.receive_native_review(auth, current) do
      :ok
    else
      why -> {:error, {:actual_native_review_receiving_held, why}}
    end
  end

  @spec selected_prompt(map(), String.t()) :: String.t()
  def selected_prompt(%{id: id}, prompt) when id in [@producer, @review] do
    config = JobLifecycle.context().binding.config
    extra =
      if id == @review do
        case SymphonyElixir.Orchestrator.completion_review_input(JobLifecycle.context().generation) do
          {:ok, record} ->
            """
            Current selected bootstrap: independently verify the already frozen implementation.
            Producer SDK/hooks have closed and actual empty receiving was retained. Use your own
            issue workspace; preserve producer files. Run exactly this pinned acceptance command:
            #{config.native_review_command}
            Read the frozen source/result metadata in the CIX-COMPLETION-INTENT comment.
            Do not create, merge or change repository/tracker state; the existing native owner
            receives your result. End with ONLY this JSON when the command and independent
            review pass: {"verdict":"PASS","candidate_sha256":"#{record["candidate_sha256"]}"}.
            If either fails, return {"verdict":"FAIL","candidate_sha256":"#{record["candidate_sha256"]}"}.
            """
          _ -> "Current selected review input is unavailable. Stop with a failed result."
        end
      else
        """
        Current selected bootstrap: the implementation is already frozen and independently
        source-reviewed. Verify the installed frozen candidate using exactly:
        #{config.native_review_command}
        Preserve source and tracker state. Return the observed check result; the existing
        orchestrator closes your SDK/hooks and delivers the frozen result to independent review.
        Do not repeat implementation or start unrelated work.
        """
      end
    prompt <> "\n\n" <> extra
  end
  def selected_prompt(_, prompt), do: prompt

  @doc "Bind the existing receiving interfaces and durable owner to an actual native entry."
  def bind_owner(%{issue: %{id: id}}, _claimed, _getter) when id != @producer, do: :not_selected

  def bind_owner(entry, claimed, owner_getter) when is_map(entry) and is_function(owner_getter, 0) do
    with %{generation: generation} = context <- entry[:job_context],
         true <- MapSet.member?(claimed, @producer),
         {:ok, frozen} <- SymphonyElixir.ReceiverInputBinding.prepare(context[:frozen_receiver_binding]),
         {:ok, expected_owner} <- owner_getter.(),
         true <- expected_owner["generation"] == generation,
         directory <- frozen["directory"],
         :ok <- File.mkdir_p(directory),
         :ok <- File.chmod(directory, 0o700),
         {:ok, journal} <-
           SymphonyElixir.ReceivingSnapshot.OwnerJournal.new(directory, owner_getter, expected_owner) do
      observer = fn record, issue -> owner_receiver_snapshot(record, issue, claimed, owner_getter) end
      provider = %{lookup: fn record -> SymphonyElixir.LinearCompletionProvider.lookup(record, observer) end,
                   publish: fn record -> SymphonyElixir.LinearCompletionProvider.publish(record, observer) end}
      {:ok, %{inputs: SymphonyElixir.ReceiverInputBinding,
              provider: provider, owner_journal: journal, owner_context: expected_owner}}
    else
      why -> {:hold, {:actual_completion_owner_not_bound, why}}
    end
  end

  def bind_owner(_, _, _), do: {:hold, :actual_completion_owner_not_bound}

  @doc "CAS-retain an accepted lifecycle record through the bound existing owner."
  def retain_owner_record(%{owner_journal: journal}, previous_digest, record) do
    SymphonyElixir.ReceivingSnapshot.OwnerJournal.compare_and_retain(journal, previous_digest, record)
  end

  @doc "Receive a verified provider result before releasing the retained owner claim."
  def receive_owner_result(%{owner_journal: journal}, receipt) do
    SymphonyElixir.ReceivingSnapshot.OwnerJournal.receive_result(journal, receipt)
  end


  defp owner_receiver_snapshot(record, issue, claimed, owner_getter) do
    receiver = record["intent"]["receiver_binding"]
    with false <- MapSet.member?(claimed, @review),
         {:ok, owner} <- owner_getter.(),
         true <- owner["generation"] == record["intent"]["producer_generation"],
         true <- owner["phase_id"] == receiver["phase_id"],
         true <- owner["allocation_id"] == receiver["allocation_id"],
         true <- owner["phase_current"] == true && owner["resource_current"] == true,
         true <- issue["inverseRelations"]["pageInfo"]["hasNextPage"] == false,
         true <- Map.has_key?(issue["inverseRelations"]["pageInfo"], "endCursor") do
      phase = %{"id" => receiver["phase_id"], "sha256" => receiver["phase_sha256"],
        "criteria_version" => receiver["criteria_version"],
        "criteria_sha256" => receiver["criteria_sha256"], "role" => receiver["role"],
        "capability" => receiver["capability"], "eligible_states" => receiver["eligible_states"],
        "read_only" => receiver["read_only"], "receiver_issue_id" => @review}
      resource = %{"allocation_id" => owner["allocation_id"], "phase_id" => owner["phase_id"],
        "phase_sha256" => receiver["phase_sha256"], "fit" => owner["resource_current"],
        "current" => owner["resource_current"], "expires_at_unix_ms" => owner["expires_epoch_ms"]}
      {:ok, %{claims_complete: true, claim: nil, dependency_pages_complete: true,
              phase: phase, resource: resource}}
    else
      why -> {:hold, {:actual_receiver_owner_observation_unconfirmed, why}}
    end
  end

  defp provider_lookup(%{lookup: lookup}, record) when is_function(lookup, 1), do: lookup.(record)
  defp provider_lookup(module, record) when is_atom(module), do: module.lookup(record)
  defp provider_publish(%{publish: publish}, record) when is_function(publish, 1), do: publish.(record)
  defp provider_publish(module, record) when is_atom(module), do: module.publish(record)

end
