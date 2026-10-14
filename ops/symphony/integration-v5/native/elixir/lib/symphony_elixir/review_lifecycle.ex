defmodule SymphonyElixir.ReviewLifecycle do
  @moduledoc """
  Data adapter to the unchanged accepted lifecycle module.
  Authentication is performed by the real owner before this call. A supplied
  verified receipt is an owner assertion, never authentication by this adapter.
  Detached Hold records must be CAS-retained by that owner before continuation.
  """
  @source_sha "b45ff104d90bde5193170c98fd951be3eb4b2610b9421cce640460b35d2000e8"
  @python "/usr/bin/python3"
  @input_limit 65_536
  @output_limit 262_144
  @deadline_ms 5_000

  def freeze_handoff(candidate, closure, author),
    do: invoke("freeze_handoff", [candidate, closure, author])
  def reconcile(record, current), do: invoke("reconcile", [record, current])
  def bind_review(record, review, current, actual_verified_receipt),
    do: invoke("bind_review", [record, review, current, actual_verified_receipt])
  def handoff(record, current, actual_verified_receipt),
    do: invoke("handoff", [record, current, actual_verified_receipt])

  defp invoke(operation, arguments) do
    with config when is_map(config) <- Application.get_env(:symphony_elixir, :native_job_backend),
         path when is_binary(path) <- config[:lifecycle_path],
         true <- Path.type(path) == :absolute,
         true <- config[:lifecycle_sha256] == @source_sha,
         {:ok, stat} <- File.lstat(path),
         true <- stat.type == :regular and stat.size == 11_739,
         {:ok, source} <- File.read(path),
         true <- byte_size(source) == 11_739 and digest(source) == @source_sha,
         python_pin when is_binary(python_pin) <- config[:lifecycle_python_sha256],
         true <- Regex.match?(~r/\A[0-9a-f]{64}\z/, python_pin),
         {:ok, python} <- File.read(@python),
         true <- digest(python) == python_pin,
         {:ok, input} <- Jason.encode(%{"operation" => operation, "arguments" => arguments}),
         true <- byte_size(input) <= @input_limit do
      run(path, input)
    else
      _ -> hold("lifecycle source, interpreter or bounded input unconfirmed")
    end
  rescue
    _ -> hold("lifecycle adapter input or binding unknown")
  catch
    _, _ -> hold("lifecycle adapter input or binding unknown")
  end

  defp run(path, input) do
    port = Port.open({:spawn_executable, @python},
      [:binary, :exit_status, :use_stdio, :stderr_to_stdout,
       {:args, ["-I", "-c", python_adapter(), path, @source_sha, input]}])
    try do
      receive_result(port, "", System.monotonic_time(:millisecond) + @deadline_ms)
    after
      close_port(port)
    end
  rescue
    _ -> hold("lifecycle data invocation unknown")
  catch
    _, _ -> hold("lifecycle data invocation unknown")
  end

  defp receive_result(port, bytes, deadline) do
    remaining = max(0, deadline - System.monotonic_time(:millisecond))
    receive do
      {^port, {:data, chunk}} when is_binary(chunk) ->
        if byte_size(bytes) + byte_size(chunk) <= @output_limit do
          receive_result(port, bytes <> chunk, deadline)
        else
          hold("lifecycle output limit exceeded")
        end
      {^port, {:exit_status, 0}} -> decode_result(bytes)
      {^port, {:exit_status, _}} -> hold("lifecycle data process did not complete")
    after
      remaining -> hold("lifecycle data deadline exceeded")
    end
  end

  defp decode_result(bytes) do
    case Jason.decode(bytes) do
      {:ok, %{"ok" => true, "record" => record}} when is_map(record) ->
        {:ok, record}
      {:ok, %{"ok" => false, "reason" => reason, "retained_record" => retained,
              "expected_record_sha256" => expected}}
          when is_binary(reason) and (is_nil(retained) or is_map(retained)) ->
        if is_nil(expected) or
             (is_binary(expected) and Regex.match?(~r/\A[0-9a-f]{64}\z/, expected)) do
          {:hold, reason, retained, expected}
        else
          hold("lifecycle hold receiving malformed")
        end
      _ -> hold("lifecycle data receiving malformed")
    end
  end

  defp close_port(port) do
    if Port.info(port) != nil, do: Port.close(port)
    :ok
  rescue
    _ -> :ok
  end

  defp hold(reason), do: {:hold, reason, nil, nil}
  defp digest(bytes), do: :crypto.hash(:sha256, bytes) |> Base.encode16(case: :lower)

  defp python_adapter do
    ~S"""
    import hashlib, json, os, signal, stat, sys
    # Intrinsic finite data-call deadline, including source read. No worker,
    # scheduler, provider, Git, claim or persistence action is created.
    signal.alarm(4)
    try:
        path, expected, encoded = sys.argv[1:]
        if len(encoded.encode("utf-8")) > 65536:
            raise ValueError("input bound")
        with open(path, "rb") as handle:
            metadata = os.fstat(handle.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size != 11739:
                raise ValueError("source identity")
            source = handle.read(11740)
        if len(source) != 11739 or hashlib.sha256(source).hexdigest() != expected:
            raise ValueError("source digest")
        module = {"__name__": "accepted_review_lifecycle", "__file__": path}
        exec(compile(source, path, "exec"), module)
        request = json.loads(encoded)
        operation, args = request["operation"], request["arguments"]
        Hold = module["Hold"]
        digest = module["_digest"]
        # Receipt is supplied only after the REAL Elixir owner authenticates the
        # actual independent worker/SDK receiving. These comparisons bind that
        # owner assertion to this call; they do not authenticate a principal.
        def review_gate(record, review, current):
            receipt = args[3]
            return (isinstance(receipt, dict) and
                    receipt.get("kind") == "review" and
                    receipt.get("verified") is True and
                    receipt.get("record_sha256") == digest(record) and
                    receipt.get("review_sha256") == digest(review) and
                    receipt.get("current_sha256") == digest(current))
        def handoff_gate(record, current):
            receipt = args[2]
            if (not isinstance(receipt, dict) or
                    receipt.get("kind") != "handoff" or
                    receipt.get("verified") is not True or
                    receipt.get("record_sha256") != digest(record) or
                    receipt.get("current_sha256") != digest(current)):
                raise Hold("actual owner handoff authentication receipt unconfirmed")
            return receipt.get("handoff_receipt")
        try:
            if operation == "freeze_handoff" and len(args) == 3:
                record = module["freeze_handoff"](*args)
            elif operation == "reconcile" and len(args) == 2:
                record = module["reconcile"](*args)
            elif operation == "bind_review" and len(args) == 4:
                record = module["bind_review"](*args[:3], review_gate)
            elif operation == "handoff" and len(args) == 3:
                record = module["handoff"](*args[:2], handoff_gate)
            else:
                raise Hold("unsupported lifecycle data call")
            result = {"ok": True, "record": record}
        except Hold as exc:
            result = {"ok": False, "reason": str(exc),
                      "retained_record": exc.retained_record,
                      "expected_record_sha256": exc.expected_record_sha256}
        output = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if len(output.encode("utf-8")) > 262144:
            raise ValueError("output bound")
        sys.stdout.write(output)
        sys.stdout.flush()
    except Exception:
        sys.stdout.write('{"ok":false,"reason":"lifecycle data execution unknown","retained_record":null,"expected_record_sha256":null}')
        sys.stdout.flush()
    """
  end
end
