defmodule SymphonyElixir.ReceiverInputBinding do
  @moduledoc """
  Pure C141-to-C142 frozen-input gate. No filesystem, provider, state or claim
  effects. Manager context keys are atoms; every retained binding/intent key is
  a string so JSON whole-record readback preserves identity. Evidence truth and
  current kernel/API provenance belong to the trusted manager/provider, not to
  this predicate module. Missing or unknown predicates HOLD.

  prepare/1 accepts exactly the eight intent fields plus directory and
  receiver_binding. freeze/3 receives the existing running entry (:issue and
  :job_context), context[:frozen_receiver_binding], and actual lifecycle proof.
  validate_receiver/3 accepts either a prepared full binding or its emitted
  intent (no directory), the selected authoritative snapshot, and context with
  :generation, :now_unix_ms and :proof. now_unix_ms must be supplied by the
  trusted current clock; this module never creates clock/claim observations.

  Receiver metadata includes explicit project_id and claim keys (nil is a
  value; absence is not), allocation_id, validity window, explicit eligible
  states, and complete blocking-dependency snapshot. The snapshot phase uses
  string keys id, sha256, criteria_version, criteria_sha256, role, capability,
  eligible_states, read_only and receiver_issue_id. Resource keys are
  allocation_id, phase_id, phase_sha256, fit, current, expires_at_unix_ms.
  Non-nil claims use identity and expires_at_unix_ms. All are caller-supplied
  evidence, never defaults or a grant produced by this module.
  """
  @producer "32f25387-085c-43f2-99ad-dba4ff28692c"
  @review "73eaf815-7a67-4d60-8ebf-5b6545f75d16"
  @team "5b9076d9-2c4e-418c-ba39-c2f931756547"
  @allocation_issue "0f0aaa27-701d-42ee-95b4-ac4ec96db428"
  @intent_fields ~w(producer_issue_id producer_generation review_issue_id head base source_sha256 artifact_sha256 criterion_sha256)
  @receiver_fields ~w(issue_id team_id project_id raw_description_sha256 phase_id phase_sha256 criteria_version criteria_sha256 role capability claim dependency_snapshot dependency_pages_complete eligible_states allocation_id not_before_unix_ms expires_at_unix_ms read_only)
  @role_labels ~w(management engineering review resources support integration hr chronicle sites)
  @domain "cix-c141-receiver-criterion-v1"

  def prepare(binding) when is_map(binding) do
    with :ok <- ensure(string_tree?(binding), :noncanonical_retained_keys),
         :ok <- exact_fields(binding, @intent_fields ++ ["directory", "receiver_binding"]),
         :ok <- intent_shape(binding),
         :ok <- ensure(directory?(binding["directory"]), :directory_unbound),
         {:ok, receiver} <- receiver_shape(binding["receiver_binding"]),
         :ok <- ensure(binding["criterion_sha256"] == combined_criterion(receiver), :criterion_binding_changed) do
      {:ok, Map.put(binding, "receiver_binding", receiver)}
    else
      {:hold, _} = hold -> hold
      _ -> {:hold, :frozen_binding_unconfirmed}
    end
  rescue
    _ -> {:hold, :malformed_frozen_binding}
  end
  def prepare(_), do: {:hold, :frozen_binding_unconfirmed}

  def freeze(entry, context, proof) when is_map(entry) and is_map(context) and is_map(proof) do
    with {:ok, binding} <- prepare(Map.get(context, :frozen_receiver_binding)),
         :ok <- ensure(producer_id(entry) == @producer, :producer_identity_changed),
         :ok <- ensure(is_map(entry[:job_context]) and entry[:job_context][:generation] == context[:generation], :entry_generation_changed),
         :ok <- lifecycle(binding, context, proof),
         :ok <- window(binding["receiver_binding"], context[:now_unix_ms]) do
      {:ok, intent(binding), binding["directory"]}
    else
      {:hold, _} = hold -> hold
      _ -> {:hold, :input_or_lifecycle_unconfirmed}
    end
  rescue
    _ -> {:hold, :malformed_input_or_lifecycle}
  end
  def freeze(_, _, _), do: {:hold, :input_or_lifecycle_unconfirmed}

  def validate_receiver(expected, snapshot, context) when is_map(snapshot) and is_map(context) do
    with {:ok, binding} <- expected_shape(expected),
         :ok <- lifecycle(binding, context, context[:proof]),
         receiver = binding["receiver_binding"],
         :ok <- window(receiver, context[:now_unix_ms]),
         :ok <- ensure(snapshot[:dependency_pages_complete] == true, :dependency_pages_unconfirmed),
         :ok <- ensure(snapshot[:claims_complete] == true and Map.has_key?(snapshot, :claim), :claims_unconfirmed),
         :ok <- claim(receiver["claim"], snapshot[:claim], context[:now_unix_ms]),
         :ok <- phase(receiver, snapshot[:phase]),
         :ok <- resource(receiver, snapshot[:resource], context[:now_unix_ms]),
         :ok <- issue(receiver, snapshot[:issue], binding, context, snapshot[:resource]) do
      {:ok, binding}
    else
      {:hold, _} = hold -> hold
      _ -> {:hold, :receiver_predicates_unconfirmed}
    end
  rescue
    _ -> {:hold, :malformed_receiver_snapshot}
  end
  def validate_receiver(_, _, _), do: {:hold, :receiver_predicates_unconfirmed}

  defp expected_shape(expected) when is_map(expected) do
    if Map.has_key?(expected, "directory") do
      prepare(expected)
    else
      with :ok <- ensure(string_tree?(expected), :noncanonical_retained_keys),
           :ok <- exact_fields(expected, @intent_fields ++ ["receiver_binding"]),
           :ok <- intent_shape(expected),
           {:ok, receiver} <- receiver_shape(expected["receiver_binding"]),
           :ok <- ensure(expected["criterion_sha256"] == combined_criterion(receiver), :criterion_binding_changed) do
        {:ok, Map.put(expected, "receiver_binding", receiver)}
      end
    end
  end
  defp expected_shape(_), do: {:hold, :frozen_binding_unconfirmed}

  defp intent_shape(binding) do
    ensure(binding["producer_issue_id"] == @producer and binding["review_issue_id"] == @review and
      present?(binding["producer_generation"]) and
      Enum.all?(~w(head base), &hex?(binding[&1], 40)) and
      Enum.all?(~w(source_sha256 artifact_sha256 criterion_sha256), &hex?(binding[&1], 64)), :producer_or_artifact_binding_invalid)
  end

  defp receiver_shape(receiver) when is_map(receiver) do
    with :ok <- exact_fields(receiver, @receiver_fields),
         :ok <- ensure(receiver["issue_id"] == @review and receiver["team_id"] == @team, :receiver_identity_changed),
         :ok <- ensure(is_nil(receiver["project_id"]) or uuid?(receiver["project_id"]), :project_binding_unconfirmed),
         :ok <- ensure(Enum.all?(~w(raw_description_sha256 phase_sha256 criteria_sha256), &hex?(receiver[&1], 64)), :receiver_hash_unconfirmed),
         :ok <- ensure(Enum.all?(~w(phase_id criteria_version capability allocation_id), &present?(receiver[&1])), :receiver_phase_unconfirmed),
         :ok <- ensure(receiver["role"] == "review" and receiver["read_only"] == true, :independent_review_capability_unconfirmed),
         :ok <- ensure(receiver["dependency_pages_complete"] == true, :frozen_dependency_pages_unconfirmed),
         :ok <- ensure(states?(receiver["eligible_states"]), :eligible_phase_states_unbound),
         :ok <- ensure(claim_shape?(receiver["claim"]), :frozen_claim_unconfirmed),
         :ok <- ensure(is_integer(receiver["not_before_unix_ms"]) and is_integer(receiver["expires_at_unix_ms"]) and receiver["not_before_unix_ms"] < receiver["expires_at_unix_ms"], :frozen_expiry_unbound),
         {:ok, deps} <- dependency_shape(receiver["dependency_snapshot"]) do
      {:ok, receiver |> Map.put("dependency_snapshot", deps) |> Map.update!("eligible_states", &Enum.sort/1)}
    else
      {:hold, _} = hold -> hold
      _ -> {:hold, :receiver_binding_unconfirmed}
    end
  end
  defp receiver_shape(_), do: {:hold, :receiver_binding_unconfirmed}

  @doc "Canonical criterion digest; provenance is verified by the current owner."
  @spec criterion_sha256(map()) :: String.t()
  def criterion_sha256(receiver), do: combined_criterion(receiver)

  defp combined_criterion(r) do
    :crypto.hash(:sha256, :erlang.term_to_binary({@domain, r["criteria_version"], r["criteria_sha256"], r["phase_id"], r["phase_sha256"], r["raw_description_sha256"], r["team_id"], r["project_id"], r["role"], r["capability"]}))
    |> Base.encode16(case: :lower)
  end

  defp lifecycle(binding, context, proof) when is_map(proof) do
    ensure(context[:generation] == binding["producer_generation"] and proof["generation"] == binding["producer_generation"] and
      proof["task_down"] == true and proof["os_reaped"] == true and proof["complete_local_registry"] == true and
      Map.has_key?(proof, "unknown_external_effects") and proof["unknown_external_effects"] == false, :producer_lifecycle_unconfirmed)
  end
  defp lifecycle(_, _, _), do: {:hold, :producer_lifecycle_unconfirmed}

  defp window(r, now) do
    ensure(is_integer(now) and now >= r["not_before_unix_ms"] and now < r["expires_at_unix_ms"], :phase_expired_or_clock_unconfirmed)
  end

  defp claim(expected, actual, now) do
    with :ok <- ensure(actual == expected and claim_shape?(actual), :claim_changed_or_unconfirmed) do
      if is_nil(actual), do: :ok, else: ensure(is_integer(now) and actual["expires_at_unix_ms"] > now, :claim_expired)
    end
  end

  defp phase(r, p) when is_map(p) do
    ensure(p["id"] == r["phase_id"] and p["sha256"] == r["phase_sha256"] and p["receiver_issue_id"] == @review and
      p["criteria_version"] == r["criteria_version"] and p["criteria_sha256"] == r["criteria_sha256"] and
      p["role"] == r["role"] and p["capability"] == r["capability"] and p["read_only"] == true and
      states?(p["eligible_states"]) and Enum.sort(p["eligible_states"]) == r["eligible_states"], :receiver_phase_changed_or_unconfirmed)
  end
  defp phase(_, _), do: {:hold, :receiver_phase_changed_or_unconfirmed}

  defp resource(r, current, now) when is_map(current) do
    ensure(current["allocation_id"] == r["allocation_id"] and current["phase_id"] == r["phase_id"] and
      current["phase_sha256"] == r["phase_sha256"] and current["fit"] == true and current["current"] == true and
      is_integer(current["expires_at_unix_ms"]) and is_integer(now) and current["expires_at_unix_ms"] > now, :resource_fit_unconfirmed)
  end
  defp resource(_, _, _), do: {:hold, :resource_fit_unconfirmed}

  defp issue(r, i, binding, context, current_resource) when is_map(i) do
    with :ok <- ensure(i["id"] == @review and is_map(i["team"]) and i["team"]["id"] == @team, :receiver_identity_changed),
         :ok <- ensure(Map.has_key?(i, "project") and project_id(i["project"]) == {:ok, r["project_id"]}, :project_changed_or_unknown),
         :ok <- ensure(is_binary(i["description"]) and hash(i["description"]) == r["raw_description_sha256"], :raw_description_changed),
         :ok <- ensure(is_map(i["state"]) and i["state"]["name"] in r["eligible_states"] and i["state"]["type"] in ["started", "unstarted"], :review_phase_not_eligible),
         {:ok, labels} <- connection(i["labels"]),
         :ok <- ensure(Enum.all?(labels, &(is_map(&1) and present?(&1["name"]))), :labels_unconfirmed),
         roles = labels |> Enum.map(& &1["name"]) |> Enum.filter(&(&1 in @role_labels)),
         :ok <- ensure(roles == [r["role"]], :accountable_role_changed),
         {:ok, relations} <- connection(i["inverseRelations"]),
         {:ok, deps} <- blocking_dependencies(relations),
         :ok <- ensure(deps == r["dependency_snapshot"], :dependency_snapshot_changed),
         :ok <- ensure(Enum.all?(deps, &dependency_satisfied?(&1, binding, context, current_resource)), :active_dependency) do
      :ok
    else
      {:hold, _} = hold -> hold
      _ -> {:hold, :receiver_issue_unconfirmed}
    end
  end
  defp issue(_, _, _, _, _), do: {:hold, :receiver_issue_unconfirmed}

  # Selected bootstrap dependencies retain their actual tracker state. A frozen,
  # reaped producer can enter independent review before that review accepts Done;
  # the issued allocation is established by the already-validated current resource.
  # No other active dependency receives this exception.
  defp dependency_satisfied?(%{"state_type" => state}, _, _, _)
      when state in ["completed", "canceled"], do: true

  defp dependency_satisfied?(%{"issue_id" => @producer, "state_type" => "started"}, binding, context, _) do
    binding["producer_issue_id"] == @producer &&
      binding["review_issue_id"] == @review &&
      lifecycle(binding, context, context[:proof]) == :ok
  end

  defp dependency_satisfied?(%{"issue_id" => @allocation_issue, "state_type" => "started"}, binding, context, current) do
    binding["producer_issue_id"] == @producer &&
      binding["review_issue_id"] == @review &&
      resource(binding["receiver_binding"], current, context[:now_unix_ms]) == :ok
  end

  defp dependency_satisfied?(_, _, _, _), do: false

  defp connection(c) when is_map(c) do
    if is_list(c["nodes"]) and is_map(c["pageInfo"]) and c["pageInfo"]["hasNextPage"] == false and Map.has_key?(c["pageInfo"], "endCursor"),
      do: {:ok, c["nodes"]}, else: {:hold, :page_end_unconfirmed}
  end
  defp connection(_), do: {:hold, :page_end_unconfirmed}

  defp blocking_dependencies(nodes) do
    if Enum.all?(nodes, &(is_map(&1) and present?(&1["id"]) and &1["type"] in ["blocks", "related"])) do
      rows = for n <- nodes, n["type"] == "blocks" do
        i = n["issue"]
        %{"id" => n["id"], "issue_id" => if(is_map(i), do: i["id"], else: nil), "state_type" => if(is_map(i) and is_map(i["state"]), do: i["state"]["type"], else: nil)}
      end
      dependency_shape(rows)
    else
      {:hold, :dependency_shape_unknown}
    end
  end

  defp dependency_shape(rows) when is_list(rows) do
    valid = Enum.all?(rows, fn row -> is_map(row) and Enum.sort(Map.keys(row)) == Enum.sort(~w(id issue_id state_type)) and present?(row["id"]) and uuid?(row["issue_id"]) and row["state_type"] in ["backlog", "unstarted", "started", "completed", "canceled"] end)
    ids = Enum.map(rows, &if(is_map(&1), do: &1["id"], else: nil))
    if valid and length(ids) == length(Enum.uniq(ids)), do: {:ok, Enum.sort_by(rows, & &1["id"])}, else: {:hold, :dependency_shape_unknown}
  end
  defp dependency_shape(_), do: {:hold, :dependency_shape_unknown}

  defp producer_id(%{issue: %{id: id}}), do: id
  defp producer_id(%{issue: %{"id" => id}}), do: id
  defp producer_id(_), do: nil
  defp intent(binding), do: Map.take(binding, @intent_fields ++ ["receiver_binding"])
  defp project_id(nil), do: {:ok, nil}
  defp project_id(%{"id" => id}) when is_binary(id), do: {:ok, id}
  defp project_id(_), do: :unknown
  defp claim_shape?(nil), do: true
  defp claim_shape?(c) when is_map(c), do: Enum.sort(Map.keys(c)) == Enum.sort(~w(identity expires_at_unix_ms)) and present?(c["identity"]) and is_integer(c["expires_at_unix_ms"])
  defp claim_shape?(_), do: false
  defp states?(s), do: is_list(s) and s != [] and Enum.all?(s, &(&1 in ["Review", "Ready"])) and length(s) == length(Enum.uniq(s))
  defp directory?(d), do: present?(d) and Path.type(d) == :absolute and d != "/" and Path.expand(d) == d and not Enum.any?(Path.split(d), &(&1 in [".", ".."]))
  defp exact_fields(map, fields), do: ensure(Enum.sort(Map.keys(map)) == Enum.sort(fields), :unknown_or_missing_binding_field)
  defp present?(x), do: is_binary(x) and String.valid?(x) and String.trim(x) != ""
  defp uuid?(x), do: is_binary(x) and Regex.match?(~r/\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z/, x)
  defp hex?(x, n), do: is_binary(x) and byte_size(x) == n and Regex.match?(~r/\A[0-9a-f]+\z/, x)
  defp hash(x), do: :crypto.hash(:sha256, x) |> Base.encode16(case: :lower)
  defp ensure(true, _), do: :ok
  defp ensure(_, reason), do: {:hold, reason}
  defp string_tree?(m) when is_map(m), do: Enum.all?(m, fn {k, v} -> is_binary(k) and string_tree?(v) end)
  defp string_tree?(l) when is_list(l), do: Enum.all?(l, &string_tree?/1)
  defp string_tree?(v), do: is_binary(v) and String.valid?(v) or is_integer(v) or v in [nil, true, false]
end
