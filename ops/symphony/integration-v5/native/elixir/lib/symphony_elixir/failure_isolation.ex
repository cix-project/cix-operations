defmodule SymphonyElixir.FailureIsolation do
  @moduledoc """
  Versioned failure state stored on the authoritative tracker issue.

  An in-flight record is written and read back before spawning a worker. An
  orphaned in-flight record after restart requires operator reconciliation.
  Only an explicit operator progress reference resets a failure streak.
  """

  @prefix "symphony-failure-v1:"

  @spec read(map() | nil) :: {:ok, map()} | {:error, atom()}
  def read(nil), do: {:ok, initial()}

  def read(record) do
    if valid?(record), do: {:ok, record}, else: {:error, :invalid_failure_record}
  end

  @spec body(map()) :: String.t()
  def body(record), do: @prefix <> Jason.encode!(record)

  @spec from_comments([map()]) :: {:ok, map()} | {:error, atom()}
  def from_comments(comments) do
    Enum.reduce_while(comments, {:ok, []}, fn comment, {:ok, records} ->
      case Map.get(comment, "body") do
        @prefix <> json ->
          case Jason.decode(json) do
            {:ok, record} ->
              if valid?(record),
                do: {:cont, {:ok, [record | records]}},
                else: {:halt, {:error, :invalid_failure_record}}

            _ ->
              {:halt, {:error, :invalid_failure_record}}
          end

        _ ->
          {:cont, {:ok, records}}
      end
    end)
    |> case do
      {:ok, records} ->
        records |> Enum.uniq() |> Enum.sort_by(& &1["sequence"]) |> chain(initial())

      error ->
        error
    end
  end

  defp chain([], record), do: {:ok, record}

  defp chain([next | rest], record) do
    if next["sequence"] == record["sequence"] + 1 and next["parent"] == record["revision"],
      do: chain(rest, next),
      else: {:error, :ambiguous_failure_history}
  end

  @spec scope(map(), String.t(), String.t()) :: {:ok, map()} | {:error, atom()}
  def scope(%{"sequence" => 0} = record, issue_id, context) do
    if is_binary(issue_id) and byte_size(issue_id) in 1..128 and is_binary(context) and
         byte_size(context) in 1..128,
       do: {:ok, Map.merge(record, %{"issue_id" => issue_id, "context" => context})},
       else: {:error, :invalid_failure_context}
  end

  def scope(%{"issue_id" => issue_id, "context" => context} = record, issue_id, context),
    do: {:ok, record}

  def scope(_record, _issue_id, _context), do: {:error, :failure_context_changed}

  @spec begin_attempt(map()) :: {:ok, map()} | {:error, atom()}
  def begin_attempt(%{"status" => "idle"} = record) do
    {:ok, advance(record, %{"status" => "inflight"})}
  end

  def begin_attempt(_record), do: {:error, :durable_failure_hold}

  @doc "An operator appends this event only after resolving/fencing the prior attempt."
  @spec resume(map(), String.t()) :: {:ok, map()} | {:error, atom()}
  def resume(record, progress_ref) when is_binary(progress_ref) do
    if byte_size(progress_ref) in 1..128 and progress_ref != record["progress_ref"] do
      {:ok,
       advance(record, %{
         "status" => "idle",
         "count" => 0,
         "failure" => nil,
         "progress_ref" => progress_ref,
         "failure_progress" => progress_ref
       })}
    else
      {:error, :new_progress_reference_required}
    end
  end

  @spec finish(map(), term(), boolean()) :: map() | {:error, atom()}
  def finish(record, reason, blocked \\ false)

  def finish(%{"status" => "inflight"} = record, reason, blocked) do
    record = Map.put(record, "observation", observation(reason))

    case identity(reason) do
      :unconfirmed ->
        advance(record, %{"status" => "blocked"})

      confirmed ->
        fingerprint = fingerprint(confirmed)

        same =
          record["failure"] == fingerprint and
            record["failure_progress"] == record["progress_ref"]

        count = if same, do: record["count"] + 1, else: 1

        advance(record, %{
          "failure" => fingerprint,
          "failure_progress" => record["progress_ref"],
          "count" => count,
          "status" =>
            if(
              blocked or confirmed == :permission_denied or permission_denied?(reason) or
                count >= 3,
              do: "blocked",
              else: "idle"
            )
        })
    end
  end

  def finish(_record, _reason, _blocked), do: {:error, :durable_failure_hold}

  @spec continue(map()) :: map() | {:error, atom()}
  def continue(%{"status" => "inflight"} = record), do: advance(record, %{"status" => "idle"})
  def continue(_record), do: {:error, :durable_failure_hold}

  @spec permission_denied?(term()) :: boolean()
  def permission_denied?(reason)
      when reason in [:permission_denied, :eacces, :eperm, :forbidden, :unauthorized], do: true

  def permission_denied?(reason) when is_tuple(reason),
    do: reason |> Tuple.to_list() |> Enum.any?(&permission_denied?/1)

  def permission_denied?(reason) when is_list(reason),
    do: Enum.any?(reason, &permission_denied?/1)

  def permission_denied?(%File.Error{reason: reason}), do: permission_denied?(reason)
  def permission_denied?(_reason), do: false

  @spec fingerprint(term()) :: String.t()
  def fingerprint(reason) do
    # Do not persist/log exception text, paths, tokens, PIDs or timestamps.
    :crypto.hash(:sha256, :erlang.term_to_binary(reason)) |> Base.encode16(case: :lower)
  end

  defp identity({:startup_stage, _stage, reason}), do: identity(reason)

  defp identity(%File.Error{reason: reason}), do: [:file_error, reason]
  defp identity(value) when is_atom(value), do: value

  defp identity({:workspace_hook_failed, hook, status, _output})
       when hook in ["after_create", "before_run", "after_run", "before_remove"] and
              is_integer(status),
       do: [:workspace_hook_failed, hook, status]

  defp identity({:workspace_hook_timeout, hook, _timeout})
       when hook in ["after_create", "before_run", "after_run", "before_remove"],
       do: [:workspace_hook_timeout, hook]

  defp identity({:workspace_prepare_failed, host, status, _output}) when is_integer(status),
    do: [:workspace_prepare_failed, fingerprint(host), status]

  defp identity({:turn_failed, %{"error" => %{"code" => code}}})
       when code in ["permission_denied", "unauthorized", "forbidden", 401, 403],
       do: :permission_denied

  defp identity({:port_exit, status}) when is_integer(status), do: [:port_exit, status]

  defp identity({:workspace_path_unreadable, _path, code}) when is_atom(code),
    do: [:workspace_path_unreadable, code]

  defp identity(value) when is_tuple(value), do: value |> Tuple.to_list() |> identity()

  defp identity(value) when is_list(value) do
    values = Enum.map(value, &identity/1)
    if :unconfirmed in values, do: :unconfirmed, else: values
  end

  defp identity(_value), do: :unconfirmed

  @doc "Safe discriminator only; does not classify failures or authorize retry."
  @spec observation(term()) :: map()
  def observation({:startup_stage, stage, reason}) when stage in [:initialize, :thread_start] do
    Map.put(observation(reason), "stage", Atom.to_string(stage))
  end

  def observation({:response_error, payload}) do
    code = if is_map(payload), do: Map.get(payload, "code"), else: nil
    %{"stage" => "unknown", "tag" => "response_error", "code" => safe_code(code)}
  end

  def observation({:port_exit, code}),
    do: %{"stage" => "unknown", "tag" => "port_exit", "code" => safe_code(code)}

  def observation(reason) when reason in [:response_timeout, :bash_not_found],
    do: %{"stage" => "unknown", "tag" => Atom.to_string(reason), "code" => nil}

  def observation(_reason), do: %{"stage" => "unknown", "tag" => "unclassified", "code" => nil}

  defp safe_code(code) when is_integer(code) and code >= -2_147_483_648 and code <= 2_147_483_647,
    do: code

  defp safe_code(_code), do: nil

  defp valid_observation?(%{"stage" => stage, "tag" => tag, "code" => code} = value) do
    map_size(value) == 3 and stage in ["unknown", "initialize", "thread_start"] and
      tag in ["response_error", "port_exit", "response_timeout", "bash_not_found", "unclassified"] and
      (is_nil(code) or (is_integer(code) and code >= -2_147_483_648 and code <= 2_147_483_647))
  end

  defp valid_observation?(_value), do: false

  defp initial do
    %{
      "version" => 1,
      "count" => 0,
      "failure" => nil,
      "failure_progress" => nil,
      "progress_ref" => nil,
      "status" => "idle",
      "revision" => nil,
      "parent" => nil,
      "sequence" => 0,
      "issue_id" => nil,
      "context" => nil
    }
  end

  defp valid?(
         %{
           "version" => 1,
           "count" => count,
           "status" => status,
           "failure" => failure,
           "failure_progress" => progress,
           "progress_ref" => reference,
           "revision" => revision,
           "parent" => parent,
           "sequence" => sequence,
           "issue_id" => issue_id,
           "context" => context
         } = record
       ) do
    (map_size(record) == 11 or
       (map_size(record) == 12 and valid_observation?(record["observation"]))) and
      is_integer(count) and count >= 0 and
      status in ["idle", "inflight", "blocked"] and
      nullable_string?(failure) and nullable_string?(progress) and
      nullable_string?(reference) and nullable_string?(revision) and nullable_string?(parent) and
      is_integer(sequence) and sequence >= 0 and nullable_string?(issue_id) and
      nullable_string?(context)
  end

  defp valid?(_record), do: false

  defp nullable_string?(value),
    do: is_nil(value) or (is_binary(value) and byte_size(value) <= 128)

  defp advance(record, changes) do
    Map.merge(
      record,
      Map.merge(changes, %{
        "parent" => record["revision"],
        "revision" => nonce(),
        "sequence" => record["sequence"] + 1
      })
    )
  end

  defp nonce, do: :crypto.strong_rand_bytes(16) |> Base.encode16(case: :lower)
end
