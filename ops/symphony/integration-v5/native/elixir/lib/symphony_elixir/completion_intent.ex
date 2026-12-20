defmodule SymphonyElixir.CompletionIntent do
  @moduledoc "A finite, source-bound review intent; uncertain submission is read back, never blindly repeated."
  @fields ~w(producer_issue_id producer_generation review_issue_id head base source_sha256 artifact_sha256 criterion_sha256)

  def key(intent) do
    @fields
    |> Enum.map(&{&1, Map.fetch!(intent, &1)})
    |> :erlang.term_to_binary()
    |> then(&:crypto.hash(:sha256, &1))
    |> Base.encode16(case: :lower)
  end

  def freeze(directory, intent, stop, metadata \\ %{})
  def freeze(directory, intent, stop, metadata) when is_map(intent) and is_map(stop) and is_map(metadata) do
    with :ok <- validate(intent),
         true <- stop["task_down"] == true and stop["os_reaped"] == true,
         true <- stop["generation"] == intent["producer_generation"],
         :ok <- File.mkdir_p(directory) do
      id = key(intent)
      true = Enum.all?(Map.keys(metadata), &(&1 == "lifecycle"))
      record = Map.merge(%{"version" => 1, "key" => id, "intent" => intent, "stop" => stop}, metadata)
      case exclusive_write(Path.join(directory, id <> ".json"), Jason.encode!(record)) do
        :ok -> {:ok, record}
        {:error, :eexist} ->
          with {:ok, bytes} <- File.read(Path.join(directory, id <> ".json")),
               {:ok, existing} <- Jason.decode(bytes),
               true <- existing == record do
            {:ok, existing}
          else
            _ -> {:hold, :intent_collision_or_unreadable}
          end
        {:error, reason} -> {:hold, {:intent_not_retained, reason}}
      end
    else
      _ -> {:hold, :binding_or_producer_stop_unconfirmed}
    end
  end

  def freeze(_, _, _, _), do: {:hold, :binding_or_producer_stop_unconfirmed}

  def reconcile(directory, record, lookup, publish) when is_function(lookup, 1) and is_function(publish, 1) do
    case validate_retained(directory, record) do
      :ok -> do_reconcile(directory, record, lookup, publish)
      _ -> {:hold, :retained_binding_invalid_or_changed}
    end
  end

  defp validate_retained(directory, record) when is_map(record) do
    intent = record["intent"]
    stop = record["stop"]
    with 1 <- record["version"],
         true <- is_map(intent) and is_map(stop),
         :ok <- validate(intent),
         true <- record["key"] == key(intent),
         true <- stop["task_down"] == true and stop["os_reaped"] == true,
         true <- stop["generation"] == intent["producer_generation"],
         {:ok, bytes} <- File.read(Path.join(directory, record["key"] <> ".json")),
         {:ok, retained} <- Jason.decode(bytes),
         true <- retained == record do
      :ok
    else
      _ -> {:error, :invalid_retained_binding}
    end
  end
  defp validate_retained(_, _), do: {:error, :invalid_retained_binding}

  defp do_reconcile(directory, record, lookup, publish) do
    expected_review = record["intent"]["review_issue_id"]
    # Callbacks belong to the selected trusted native operator. No issue is
    # created and no worker is dispatched by this component.
    case lookup.(record) do
      {:received, key, source, artifact} ->
        if key == record["key"] and source == record["intent"]["source_sha256"] and artifact == record["intent"]["artifact_sha256"],
          do: {:received, key}, else: {:hold, :review_input_changed}

      {:eligible_absent, ^expected_review} ->
        marker = Path.join(directory, record["key"] <> ".submission")
        case exclusive_write(marker, record["key"]) do
          :ok ->
            _ = publish.(record)
            # Successful invocation is not receiving. The same exact input
            # must be read back, even after a reported successful write.
            case lookup.(record) do
              {:received, key, source, artifact} ->
                if key == record["key"] and source == record["intent"]["source_sha256"] and artifact == record["intent"]["artifact_sha256"],
                  do: {:received, key}, else: {:hold, :review_input_changed}
              _ -> {:hold, :submission_outcome_unconfirmed}
            end
          {:error, :eexist} -> {:hold, :submission_outcome_unconfirmed}
          {:error, reason} -> {:hold, {:submission_not_retained, reason}}
        end

      _ -> {:hold, :reviewer_not_eligible_or_readback_unconfirmed}
    end
  end

  defp validate(intent) do
    valid = Enum.all?(@fields, &(is_binary(intent[&1]) and intent[&1] != "")) and
      intent["producer_issue_id"] != intent["review_issue_id"] and
      Enum.all?(~w(head base), &Regex.match?(~r/\A[0-9a-f]{40}\z/, intent[&1] || "")) and
      Enum.all?(~w(source_sha256 artifact_sha256 criterion_sha256), &Regex.match?(~r/\A[0-9a-f]{64}\z/, intent[&1] || ""))
    if valid, do: :ok, else: {:error, :invalid_intent}
  end

  defp exclusive_write(path, bytes) do
    case File.open(path, [:write, :exclusive, :binary]) do
      {:ok, file} ->
        try do
          with :ok <- IO.binwrite(file, bytes), :ok <- :file.sync(file), do: :ok
        after
          File.close(file)
        end
      error -> error
    end
  end
end
