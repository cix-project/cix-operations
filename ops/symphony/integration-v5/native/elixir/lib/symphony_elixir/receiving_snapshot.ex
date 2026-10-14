defmodule SymphonyElixir.ReceivingSnapshot do
  @moduledoc "Read-only, boot/current-time bound owner metadata; missing evidence never grants receiving."
  import Bitwise
  def current(record) do
    with config when is_map(config) <- Application.get_env(:symphony_elixir, :receiving_snapshot),
         {:ok, stat} <- File.lstat(config.path),
         true <- stat.type == :regular and stat.uid == 0 and (stat.mode &&& 0o022) == 0,
         {:ok, bytes} <- File.read(config.path),
         true <- Base.encode16(:crypto.hash(:sha256, bytes), case: :lower) == config.sha256,
         {:ok, snapshot} <- Jason.decode(bytes),
         {:ok, current_boot} <- File.read("/proc/sys/kernel/random/boot_id"),
         true <- snapshot["boot_id"] == String.trim(current_boot),
         true <- snapshot["receiver_issue_id"] == record["intent"]["review_issue_id"],
         true <- snapshot["producer_generation"] == record["intent"]["producer_generation"],
         observed when is_integer(observed) <- snapshot["observed_unix_ms"],
         now <- System.system_time(:millisecond),
         true <- observed <= now and now - observed <= 5_000,
         true <- snapshot["claims_complete"] == true and Map.has_key?(snapshot, "claim"),
         true <- snapshot["dependency_pages_complete"] == true,
         true <- is_map(snapshot["phase"]) and is_map(snapshot["resource"]) do
      {:ok, %{claims_complete: true, claim: snapshot["claim"],
        dependency_pages_complete: true, phase: snapshot["phase"], resource: snapshot["resource"]}}
    else
      _ -> {:hold, :current_owner_claim_phase_resource_snapshot_unsupplied}
    end
  rescue
    _ -> {:hold, :current_owner_snapshot_unreadable}
  end
end

defmodule SymphonyElixir.ReceivingSnapshot.OwnerJournal do
  @moduledoc """
  Existing-owner file journal in the SAME CompletionIntent directory.
  No process, registry, dispatcher or provider is created. The trusted zero-arity
  getter reads the actual Orchestrator owner; caller payload flags grant nothing.
  Methods take the journal struct first. Acknowledgements are literal true or
  {:hold, reason}. Owner/provider glue must stop on every non-true write result.

  new/3 initializes once, before effects, with a durable seed marker. A missing
  journal after seeding is UNKNOWN and is never silently reset. Failed owners
  leave their exclusive lock for explicit existing-owner reconciliation.
  """
  import Bitwise
  defstruct [:directory, :owner_getter, :expected_owner]
  @ids [:claim_id, :generation, :boot_id, :actor_id, :phase_id, :allocation_id]
  @journal ".owner-journal.json"
  @seed ".owner-journal.seed"
  @lock ".owner-journal.lock"

  def new(directory, getter, expected) when is_binary(directory) and is_function(getter, 0) and is_map(expected) do
    j = %__MODULE__{directory: directory, owner_getter: getter, expected_owner: identity(expected)}
    with true <- Path.type(directory) == :absolute and Path.expand(directory) == directory,
         true <- valid_identity?(j.expected_owner),
         {:ok, %File.Stat{type: :directory, mode: mode}} <- File.lstat(directory),
         true <- (mode &&& 0o022) == 0,
         true <- verify_current_owner(j, expected),
         true <- locked(j, fn -> initialize(j) end) do
      {:ok, j}
    else
      _ -> {:hold, :owner_journal_not_initialized}
    end
  rescue
    _ -> {:hold, :owner_journal_not_initialized}
  end
  def new(_, _, _), do: {:hold, :owner_journal_not_initialized}

  def verify_current_owner(%__MODULE__{} = j, context) when is_map(context) do
    current = case j.owner_getter.() do
      {:ok, m} when is_map(m) -> m
      m when is_map(m) -> m
      _ -> %{}
    end
    now = System.system_time(:millisecond)
    with true <- identity(context) == j.expected_owner,
         true <- identity(current) == j.expected_owner,
         true <- valid_identity?(j.expected_owner),
         true <- field(current, :exclusive_writer) === true,
         true <- field(current, :phase_current) === true,
         true <- field(current, :resource_current) === true,
         observed when is_integer(observed) <- field(current, :observed_unix_ms),
         expires when is_integer(expires) <- field(current, :expires_epoch_ms),
         true <- observed <= now and now - observed <= 5_000 and now < expires,
         {:ok, boot} <- File.read("/proc/sys/kernel/random/boot_id"),
         true <- String.trim(boot) == j.expected_owner["boot_id"] do
      true
    else
      _ -> false
    end
  rescue
    _ -> false
  catch
    _, _ -> false
  end
  def verify_current_owner(_, _), do: false

  @spec canonical_digest(term()) :: String.t()
  def canonical_digest(value), do: digest(value)

  @spec current_record(map()) :: {:ok, map(), String.t()} | {:hold, term()}
  def current_record(%__MODULE__{} = j) do
    locked(j, fn ->
      with {:ok, %{"record" => record}} <- read_doc(j), true <- is_map(record) do
        {:ok, record, digest(record)}
      else
        _ -> {:hold, :owner_record_unavailable}
      end
    end)
  end

  def compare_and_retain(%__MODULE__{} = j, previous, record) when is_map(record) do
    transact(j, fn doc ->
      old = doc["record"]
      matches = if is_nil(previous), do: is_nil(old), else: hex?(previous) and is_map(old) and digest(old) == previous
      if matches do
        {:write, Map.put(doc, "record", record)}
      else
        {:hold, :owner_record_cas_mismatch}
      end
    end)
  end
  def compare_and_retain(_, _, _), do: {:hold, :owner_record_cas_mismatch}

  def effect_state(%__MODULE__{} = j, key) do
    if hex?(key) do
      locked(j, fn ->
        with {:ok, doc} <- read_doc(j) do
          case doc["effects"][key] do
            nil -> "NOT_ISSUED"
            %{"state" => state} when state in ["INTENT_RECEIVED", "UNKNOWN", "RESULT_RECEIVED"] -> state
            _ -> {:hold, :owner_effect_state_unknown}
          end
        end
      end)
    else
      {:hold, :owner_effect_key_unbound}
    end
  end
  def effect_state(_, _), do: {:hold, :owner_effect_key_unbound}

  def receive_intent(%__MODULE__{} = j, intent) when is_map(intent) do
    key = intent["candidate_sha256"]
    if hex?(key) and hex?(intent["review_receipt_sha256"]) do
      transact(j, fn doc ->
        # A second caller that read NOT_ISSUED earlier cannot issue twice.
        if Map.has_key?(doc["effects"], key) do
          {:hold, :owner_intent_already_issued_readback_only}
        else
          entry = %{"state" => "INTENT_RECEIVED", "intent" => intent, "results" => []}
          {:write, put_in(doc, ["effects", key], entry)}
        end
      end)
    else
      {:hold, :owner_intent_unbound}
    end
  end
  def receive_intent(_, _), do: {:hold, :owner_intent_unbound}

  def mark_unknown(%__MODULE__{} = j, key) do
    transact(j, fn doc ->
      case doc["effects"][key] do
        %{"state" => "RESULT_RECEIVED"} -> {:write, doc}
        %{"intent" => _} = entry -> {:write, put_in(doc, ["effects", key], Map.put(entry, "state", "UNKNOWN"))}
        _ -> {:hold, :owner_unknown_without_intent}
      end
    end)
  end
  def mark_unknown(_, _), do: {:hold, :owner_unknown_without_intent}

  def receive_result(%__MODULE__{} = j, receipt) when is_map(receipt) do
    key = receipt["candidate_sha256"]
    if hex?(key) and hex?(receipt["review_receipt_sha256"]) do
      transact(j, fn doc ->
        case doc["effects"][key] do
          %{"intent" => intent, "results" => results} = entry when is_list(results) ->
            same_review = intent["review_receipt_sha256"] == receipt["review_receipt_sha256"]
            same_result = results == [] or result_identity(List.last(results)) == result_identity(receipt)
            if same_review and same_result do
              # Keep original receipts. Re-receiving after lost ACK is durable,
              # not permission to call merge a second time.
              received = if Enum.any?(results, &(digest(&1) == digest(receipt))), do: results, else: results ++ [receipt]
              {:write, put_in(doc, ["effects", key], Map.merge(entry, %{"state" => "RESULT_RECEIVED", "results" => received}))}
            else
              {:hold, :owner_result_identity_changed}
            end
          _ -> {:hold, :owner_result_without_intent}
        end
      end)
    else
      {:hold, :owner_result_unbound}
    end
  end
  def receive_result(_, _), do: {:hold, :owner_result_unbound}

  defp transact(j, change) do
    locked(j, fn ->
      with {:ok, doc} <- read_doc(j) do
        case change.(doc) do
          {:write, updated} -> write_doc(j, updated)
          {:hold, _} = hold -> hold
          _ -> {:hold, :owner_transaction_unconfirmed}
        end
      end
    end)
  end

  defp locked(j, fun) do
    if verify_current_owner(j, j.expected_owner) do
      path = Path.join(j.directory, @lock)
      case File.open(path, [:write, :binary, :exclusive]) do
        {:ok, io} ->
          result = try do
            with :ok <- File.chmod(path, 0o600),
                 :ok <- IO.binwrite(io, canonical(j.expected_owner)),
                 :ok <- :file.sync(io),
                 :ok <- sync_directory(j.directory),
                 true <- verify_current_owner(j, j.expected_owner) do
              fun.()
            else
              _ -> {:hold, :owner_lock_unconfirmed}
            end
          rescue
            _ -> {:hold, :owner_journal_io_unknown}
          catch
            _, _ -> {:hold, :owner_journal_io_unknown}
          end
          with :ok <- File.close(io), :ok <- File.rm(path), :ok <- sync_directory(j.directory) do
            result
          else
            _ -> {:hold, :owner_unlock_unconfirmed}
          end
        _ -> {:hold, :owner_exclusive_lock_unavailable}
      end
    else
      {:hold, :owner_claim_phase_resource_not_current}
    end
  rescue
    _ -> {:hold, :owner_journal_io_unknown}
  end

  defp initialize(j) do
    journal = Path.join(j.directory, @journal)
    seed = Path.join(j.directory, @seed)
    case File.lstat(journal) do
      {:ok, %File.Stat{type: :regular}} ->
        with {:ok, bytes} <- File.read(seed),
             true <- bytes == canonical(j.expected_owner),
             {:ok, _} <- read_doc(j) do
          true
        else
          _ -> {:hold, :owner_existing_journal_unconfirmed}
        end
      {:error, :enoent} ->
        # Exclusive seed is never removed. If creation/ACK fails, reopening
        # cannot fabricate an empty NOT_ISSUED ledger.
        with {:error, :enoent} <- File.lstat(seed),
             :ok <- write_exclusive(seed, canonical(j.expected_owner)),
             :ok <- sync_directory(j.directory) do
          write_doc(j, %{"version" => 1, "owner" => j.expected_owner, "record" => nil, "effects" => %{}})
        else
          _ -> {:hold, :owner_seeded_journal_missing_or_unknown}
        end
      _ -> {:hold, :owner_journal_unconfirmed}
    end
  end

  defp read_doc(j) do
    path = Path.join(j.directory, @journal)
    with {:ok, %File.Stat{type: :regular, mode: mode}} <- File.lstat(path),
         true <- (mode &&& 0o022) == 0,
         {:ok, bytes} <- File.read(path),
         {:ok, %{"version" => 1, "owner" => owner, "record" => record, "effects" => effects} = doc} <- Jason.decode(bytes),
         true <- owner == j.expected_owner and is_map(effects) and (is_nil(record) or is_map(record)),
         true <- verify_current_owner(j, j.expected_owner) do
      {:ok, doc}
    else
      _ -> {:hold, :owner_retained_journal_unavailable}
    end
  end

  defp write_doc(j, doc) do
    bytes = canonical(doc)
    path = Path.join(j.directory, @journal)
    tmp = path <> ".pending-" <> Integer.to_string(System.unique_integer([:positive, :monotonic]))
    with true <- verify_current_owner(j, j.expected_owner),
         :ok <- write_exclusive(tmp, bytes),
         true <- verify_current_owner(j, j.expected_owner),
         :ok <- File.rename(tmp, path),
         :ok <- sync_directory(j.directory),
         {:ok, retained} <- File.read(path),
         true <- retained == bytes,
         true <- verify_current_owner(j, j.expected_owner) do
      true
    else
      _ -> {:hold, :owner_write_receiving_unknown}
    end
  end

  defp write_exclusive(path, bytes) do
    case File.open(path, [:write, :binary, :exclusive]) do
      {:ok, io} ->
        result = with :ok <- File.chmod(path, 0o600),
                      :ok <- IO.binwrite(io, bytes),
                      :ok <- :file.sync(io), do: :ok
        closed = File.close(io)
        if result == :ok and closed == :ok, do: :ok, else: {:error, :owner_file_sync_unknown}
      error -> error
    end
  end

  defp sync_directory(directory) do
    case :file.open(String.to_charlist(directory), [:read, :directory]) do
      {:ok, io} ->
        result = :file.sync(io)
        closed = :file.close(io)
        if result == :ok and closed == :ok, do: :ok, else: {:error, :owner_directory_sync_unknown}
      error -> error
    end
  end

  defp identity(map), do: Map.new(@ids, fn key -> {Atom.to_string(key), field(map, key)} end)
  defp valid_identity?(map), do: Enum.all?(@ids, &(is_binary(map[Atom.to_string(&1)]) and String.trim(map[Atom.to_string(&1)]) != ""))
  defp field(map, key), do: Map.get(map, Atom.to_string(key), Map.get(map, key))
  defp hex?(x), do: is_binary(x) and byte_size(x) == 64 and Regex.match?(~r/\A[0-9a-f]{64}\z/, x)
  defp result_identity(r), do: Map.take(r, ~w(candidate_sha256 review_receipt_sha256 status merge_sha merge_tree))

  defp digest(value), do: :crypto.hash(:sha256, canonical(value)) |> Base.encode16(case: :lower)
  defp canonical(value), do: IO.iodata_to_binary(json(value))
  defp json(m) when is_map(m) do
    entries = m |> Enum.sort_by(fn {key, _} -> key end) |> Enum.map(fn
      {key, value} when is_binary(key) -> [Jason.encode!(key), ":", json(value)]
      _ -> raise ArgumentError, "owner journal requires string keys"
    end)
    ["{", Enum.intersperse(entries, ","), "}"]
  end
  defp json(xs) when is_list(xs), do: ["[", Enum.intersperse(Enum.map(xs, &json/1), ","), "]"]
  defp json(x) when is_binary(x) or is_integer(x) or x in [nil, true, false], do: Jason.encode!(x)
  defp json(_), do: raise ArgumentError, "owner journal requires canonical JSON data"
end
