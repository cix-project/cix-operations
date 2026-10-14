defmodule SymphonyElixir.LinearCompletionProvider do
  @moduledoc "Existing-review receiving only; raw tuple drift, blocked phase or unknown mutation holds."
  alias SymphonyElixir.{Linear.Client, ReceiverInputBinding, ReceivingSnapshot}
  @review "73eaf815-7a67-4d60-8ebf-5b6545f75d16"
  @query """
  query($id:String!,$after:String){issue(id:$id){id description project{id} state{id name type}
  team{id states(first:50){nodes{id name} pageInfo{hasNextPage endCursor}}}
  labels(first:50){nodes{id name} pageInfo{hasNextPage endCursor}}
  inverseRelations(first:50){nodes{id type issue{id state{type}}} pageInfo{hasNextPage endCursor}}
  comments(first:100,after:$after){nodes{id body} pageInfo{hasNextPage endCursor}}}}
  """

  def lookup(record) do
    with {:ok, issue} <- read_issue(),
         {:ok, _} <- validate(record, issue) do
      case {Enum.find(issue["comments"]["nodes"], &(&1["body"] == marker(record))), issue["state"]["name"]} do
        {nil, _} -> {:eligible_absent, @review}
        {_, "Ready"} -> {:received, record["key"], record["intent"]["source_sha256"], record["intent"]["artifact_sha256"]}
        _ -> {:hold, :partial_receiving_not_ready}
      end
    else
      why -> {:hold, {:current_receiver_unconfirmed, why}}
    end
  rescue
    _ -> {:hold, :current_receiver_unreadable}
  end

  def publish(record) do
    with {:ok, issue} <- read_issue(),
         {:ok, _} <- validate(record, issue),
         true <- "Ready" in record["intent"]["receiver_binding"]["eligible_states"],
         false <- Enum.any?(issue["comments"]["nodes"], &(&1["body"] == marker(record))),
         false <- issue["team"]["states"]["pageInfo"]["hasNextPage"],
         %{ "id" => ready } <- Enum.find(issue["team"]["states"]["nodes"], &(&1["name"] == "Ready")) do
      # These writes are not transactional/CAS. A partial or lost ACK remains
      # UNKNOWN until exact full marker + Ready readback; never blindly retry.
      Client.graphql("""
      mutation($id:String!,$body:String!,$state:String!){
      commentCreate(input:{issueId:$id,body:$body}){success}
      issueUpdate(id:$id,input:{stateId:$state}){success}}
      """, %{"id" => @review, "body" => marker(record), "state" => ready})
    else
      why -> {:hold, {:fresh_review_phase_not_eligible, why}}
    end
  rescue
    _ -> {:hold, :publication_outcome_unknown}
  end


  @doc "Freeze current raw review metadata through the existing authenticated Linear client."
  @spec freeze_receiver(map(), map(), integer()) :: {:ok, map()} | {:hold, term()}
  def freeze_receiver(template, phase, expires) do
    with {:ok, issue} <- read_issue(),
         true <- issue["id"] == @review &&
                 issue["team"]["id"] == "5b9076d9-2c4e-418c-ba39-c2f931756547",
         true <- is_binary(issue["description"]),
         true <- issue["labels"]["pageInfo"]["hasNextPage"] == false &&
                 issue["inverseRelations"]["pageInfo"]["hasNextPage"] == false,
         roles <- Enum.filter(Enum.map(issue["labels"]["nodes"], & &1["name"]),
                              &(&1 in ~w(management engineering review resources support integration hr chronicle sites))),
         true <- roles == ["review"],
         true <- issue["state"]["name"] in ["Ready", "Review", "In Progress"],
         {:ok, start, _} <- DateTime.from_iso8601(phase["t0_utc"]),
         dependencies <- (for row <- issue["inverseRelations"]["nodes"], row["type"] == "blocks" do
           %{"id" => row["id"], "issue_id" => row["issue"]["id"],
             "state_type" => row["issue"]["state"]["type"]}
         end),
         raw_hash <- hash(issue["description"]),
         receiver <- %{"issue_id" => @review, "team_id" => issue["team"]["id"],
           "project_id" => if(is_nil(issue["project"]), do: nil, else: issue["project"]["id"]),
           "raw_description_sha256" => raw_hash, "phase_id" => phase["identity"],
           "phase_sha256" => template["phase_sha256"], "criteria_version" => "cix141-existing-launcher-v1",
           "criteria_sha256" => raw_hash, "role" => "review", "capability" => "independent_read_only_review",
           "claim" => nil, "dependency_snapshot" => Enum.sort_by(dependencies, & &1["id"]),
           "dependency_pages_complete" => true, "eligible_states" => ["Ready", "Review"],
           "allocation_id" => phase["allocation"], "not_before_unix_ms" => DateTime.to_unix(start, :millisecond),
           "expires_at_unix_ms" => expires, "read_only" => true},
         frozen <- template["frozen_receiver_binding"]
           |> Map.put("receiver_binding", receiver)
           |> Map.put("criterion_sha256", ReceiverInputBinding.criterion_sha256(receiver)) do
      {:ok, frozen}
    else
      why -> {:hold, {:actual_receiver_metadata_not_current, why}}
    end
  rescue
    _ -> {:hold, :actual_receiver_metadata_unreadable}
  end


  @spec receive_review_result(String.t(), map(), map(), map()) :: {:received, String.t()} | {:hold, term()}
  def receive_review_result(directory, record, proof, receiver) do
    body = "CIX-NATIVE-INDEPENDENT-REVIEW-RESULT\n" <> Jason.encode!(%{"lifecycle" => record, "review_stop" => proof})
    lookup = fn ->
      with {:ok, issue} <- read_issue(),
           true <- issue["id"] == @review &&
                   hash(issue["description"]) == receiver["raw_description_sha256"],
           true <- issue["team"]["id"] == receiver["team_id"],
           roles <- Enum.filter(Enum.map(issue["labels"]["nodes"], & &1["name"]),
                          &(&1 in ~w(management engineering review resources support integration hr chronicle sites))),
           true <- roles == ["review"] do
        case Enum.find(issue["comments"]["nodes"], &(&1["body"] == body)) do
          %{"id" => id} -> {:received, id}
          nil -> :absent
        end
      else
        _ -> {:hold, :current_review_result_receiving_unconfirmed}
      end
    end
    case lookup.() do
      {:received, _} = received -> received
      :absent ->
        submission = Path.join(directory, record["candidate_sha256"] <> ".review-submission")
        case File.open(submission, [:write, :binary, :exclusive]) do
          {:ok, io} ->
            written = with :ok <- IO.binwrite(io, body), :ok <- :file.sync(io), do: :ok
            :ok = File.close(io)
            if written == :ok do
              _ = Client.graphql("mutation($id:String!,$body:String!){commentCreate(input:{issueId:$id,body:$body}){success}}",
                    %{"id" => @review, "body" => body})
              case lookup.() do
                {:received, _} = received -> received
                _ -> {:hold, :review_result_write_unknown_readback_only}
              end
            else
              {:hold, :review_result_intent_not_received}
            end
          {:error, :eexist} ->
            case lookup.() do
              {:received, _} = received -> received
              _ -> {:hold, :review_result_write_unknown_readback_only}
            end
          _ -> {:hold, :review_result_submission_not_received}
        end
      hold -> hold
    end
  rescue
    _ -> {:hold, :review_result_receiving_unknown}
  end

  defp hash(bytes), do: :crypto.hash(:sha256, bytes) |> Base.encode16(case: :lower)

  defp validate(record, issue) do
    with {:ok, metadata} <- ReceivingSnapshot.current(record) do
      ReceiverInputBinding.validate_receiver(record["intent"], Map.put(metadata, :issue, issue),
        %{generation: record["intent"]["producer_generation"], now_unix_ms: System.system_time(:millisecond), proof: record["stop"]})
    end
  end

  defp read_issue, do: pages(nil, nil, [], MapSet.new(), System.monotonic_time(:millisecond) + 5_000)
  defp pages(cursor, frozen, nodes, seen, deadline) do
    with true <- System.monotonic_time(:millisecond) < deadline,
         {:ok, %{"data" => %{"issue" => issue}}} <- Client.graphql(@query, %{"id" => @review, "after" => cursor}),
         true <- issue["id"] == @review,
         fingerprint <- Map.delete(issue, "comments"),
         true <- is_nil(frozen) or frozen == fingerprint,
         %{"nodes" => page, "pageInfo" => info} <- issue["comments"],
         true <- is_list(page) and Map.has_key?(info, "endCursor"),
         true <- Enum.all?(~w(labels inverseRelations), &(issue[&1]["pageInfo"]["hasNextPage"] == false and Map.has_key?(issue[&1]["pageInfo"], "endCursor"))) do
      case info["hasNextPage"] do
        false -> {:ok, put_in(issue, ["comments", "nodes"], nodes ++ page)}
        true ->
          next = info["endCursor"]
          if is_binary(next) and next != cursor and !MapSet.member?(seen, next),
            do: pages(next, fingerprint, nodes ++ page, MapSet.put(seen, next), deadline),
            else: {:hold, :comment_cursor_loop_or_unknown}
        _ -> {:hold, :comment_page_end_unknown}
      end
    else
      _ -> {:hold, :raw_receiver_changed_pages_or_read_budget_unconfirmed}
    end
  end
  defp marker(record), do: "CIX-COMPLETION-INTENT\n" <> Jason.encode!(record)

  # The observer is bound by the existing owner, never by a worker payload.
  def lookup(record, observer) when is_function(observer, 2) do
    with {:ok, issue} <- read_issue(),
         {:ok, _} <- validate_observed(record, issue, observer) do
      case {Enum.find(issue["comments"]["nodes"], &(&1["body"] == marker(record))), issue["state"]["name"]} do
        {nil, _} -> {:eligible_absent, @review}
        {_, "Ready"} -> {:received, record["key"], record["intent"]["source_sha256"], record["intent"]["artifact_sha256"]}
        _ -> {:hold, :partial_receiving_not_ready}
      end
    else
      why -> {:hold, {:current_owner_receiver_unconfirmed, why}}
    end
  end

  def publish(record, observer) when is_function(observer, 2) do
    with {:ok, issue} <- read_issue(),
         {:ok, _} <- validate_observed(record, issue, observer),
         true <- "Ready" in record["intent"]["receiver_binding"]["eligible_states"],
         false <- Enum.any?(issue["comments"]["nodes"], &(&1["body"] == marker(record))),
         false <- issue["team"]["states"]["pageInfo"]["hasNextPage"],
         %{"id" => ready} <- Enum.find(issue["team"]["states"]["nodes"], &(&1["name"] == "Ready")) do
      Client.graphql("""
      mutation($id:String!,$body:String!,$state:String!){
      commentCreate(input:{issueId:$id,body:$body}){success}
      issueUpdate(id:$id,input:{stateId:$state}){success}}
      """, %{"id" => @review, "body" => marker(record), "state" => ready})
    else
      why -> {:hold, {:fresh_owner_review_phase_not_eligible, why}}
    end
  end

  defp validate_observed(record, issue, observer) do
    with {:ok, metadata} <- observer.(record, issue) do
      ReceiverInputBinding.validate_receiver(record["intent"], Map.put(metadata, :issue, issue),
        %{generation: record["intent"]["producer_generation"],
          now_unix_ms: System.system_time(:millisecond), proof: record["stop"]})
    end
  end

end
