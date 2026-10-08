defmodule SymphonyElixir.FailureIsolationTest do
  use ExUnit.Case, async: false
  alias SymphonyElixir.{FailureIsolation, Linear.Client, Tracker.Issue}

  defp initial do
    {:ok, record} = FailureIsolation.from_comments([])
    record
  end

  defp comment(record), do: %{"body" => FailureIsolation.body(record)}

  defp failed(record, reason) do
    {:ok, started} = FailureIsolation.begin_attempt(record)
    {started, FailureIsolation.finish(started, reason)}
  end

  test "initial failure plus two same confirmed setup failures blocks after restart" do
    {a, b} = failed(initial(), {:workspace_hook_failed, "before_run", 7, "secret-one"})
    {:ok, reread} = FailureIsolation.from_comments([comment(a), comment(b)])
    {c, d} = failed(reread, {:workspace_hook_failed, "before_run", 7, "changed-output"})
    {e, f} = failed(d, {:workspace_hook_failed, "before_run", 7, "other-output"})
    {:ok, restarted} = FailureIsolation.from_comments(Enum.map([f, e, d, c, b, a], &comment/1))
    assert restarted["count"] == 3
    assert restarted["status"] == "blocked"
    assert {:error, :durable_failure_hold} = FailureIsolation.begin_attempt(restarted)
    refute String.contains?(FailureIsolation.body(restarted), "secret")
  end

  test "normal continuation and runtime messages do not reset streak; distinct status does" do
    {_a, b} = failed(initial(), {:workspace_hook_failed, "before_run", 7, ""})
    {:ok, started} = FailureIsolation.begin_attempt(b)
    continued = FailureIsolation.continue(started)
    assert continued["count"] == 1
    {_c, d} = failed(continued, {:workspace_hook_failed, "before_run", 8, ""})
    assert d["count"] == 1
    assert d["failure"] != b["failure"]
  end

  test "typed permission denial blocks immediately without path or exception message" do
    {_a, b} =
      failed(initial(), %File.Error{reason: :eacces, path: "/secret/path", action: "read"})

    assert b["status"] == "blocked"
    assert b["count"] == 1
    refute String.contains?(FailureIsolation.body(b), "/secret")
  end

  test "restart never dispatches orphaned inflight or an opaque failure" do
    {:ok, a} = FailureIsolation.begin_attempt(initial())
    {:ok, restarted} = FailureIsolation.from_comments([comment(a)])
    assert {:error, :durable_failure_hold} = FailureIsolation.begin_attempt(restarted)

    b =
      FailureIsolation.finish(
        a,
        {%RuntimeError{message: "token"}, [{__MODULE__, :test, 0, [line: 12]}]}
      )

    assert b["status"] == "blocked"
    assert b["count"] == 0
  end

  test "operator resolution requires new reference; resumes without reviving prior streak" do
    {_a, b} = failed(initial(), :permission_denied)
    {:ok, resolved} = FailureIsolation.resume(b, "accepted-resolution-1")
    assert resolved["count"] == 0
    assert resolved["status"] == "idle"

    assert {:error, :new_progress_reference_required} =
             FailureIsolation.resume(resolved, "accepted-resolution-1")

    {_c, d} = failed(resolved, :permission_denied)
    assert d["count"] == 1
  end

  test "duplicate event is idempotent; fork, missing parent and malformed state hold" do
    {:ok, a} = FailureIsolation.begin_attempt(initial())
    assert {:ok, ^a} = FailureIsolation.from_comments([comment(a), comment(a)])
    {:ok, other} = FailureIsolation.begin_attempt(initial())

    assert {:error, :ambiguous_failure_history} =
             FailureIsolation.from_comments([comment(a), comment(other)])

    b = FailureIsolation.continue(a)
    assert {:error, :ambiguous_failure_history} = FailureIsolation.from_comments([comment(b)])

    assert {:error, :invalid_failure_record} =
             FailureIsolation.from_comments([%{"body" => "symphony-failure-v1:{}"}])
  end

  test "invalid scope cannot produce an append; changed issue/source context holds" do
    assert {:error, :invalid_failure_context} =
             FailureIsolation.scope(initial(), "id", String.duplicate("x", 129))

    {:ok, scoped} = FailureIsolation.scope(initial(), "id", "source-sha")
    {:ok, started} = FailureIsolation.begin_attempt(scoped)
    {:ok, reread} = FailureIsolation.from_comments([comment(started)])
    assert {:ok, ^reread} = FailureIsolation.scope(reread, "id", "source-sha")

    assert {:error, :failure_context_changed} =
             FailureIsolation.scope(reread, "different", "source-sha")

    assert {:error, :failure_context_changed} = FailureIsolation.scope(reread, "id", "new-source")
    denied = FailureIsolation.finish(started, {:turn_failed, %{"error" => %{"code" => 403}}})
    assert denied["status"] == "blocked"
    assert denied["count"] == 1
  end

  test "Linear unknown append outcome resolves by exact readback, never duplicate write" do
    {:ok, store} = Agent.start_link(fn -> %{comments: [], writes: 0} end)
    on_exit(fn -> if Process.alive?(store), do: Agent.stop(store) end)

    request = fn payload, _headers ->
      if String.contains?(payload["query"], "mutation SymphonyFailureRecord") do
        body = payload["variables"]["input"]["body"]

        Agent.update(store, fn s ->
          %{s | comments: s.comments ++ [%{"body" => body}], writes: s.writes + 1}
        end)

        {:error, :simulated_timeout}
      else
        comments = Agent.get(store, & &1.comments)

        {:ok,
         %{
           status: 200,
           body: %{
             "data" => %{
               "issue" => %{
                 "comments" => %{"nodes" => comments, "pageInfo" => %{"hasNextPage" => false}}
               }
             }
           }
         }}
      end
    end

    opts = [
      tracker_settings: %{api_key: "test-only", endpoint: "https://unused.invalid"},
      request_fun: request
    ]

    issue = %Issue{id: "test-issue", description: "human text"}
    {:ok, next} = FailureIsolation.begin_attempt(initial())
    assert {:ok, ^next} = Client.persist_failure_record(issue, next, opts)
    assert issue.description == "human text"
    assert {:ok, _} = Client.persist_failure_record(issue, next, opts)
    assert Agent.get(store, & &1.writes) == 1
  end

  test "paginated read reconstructs durable chain and rejects partial GraphQL errors" do
    {a, b} = failed(initial(), :setup_failed)

    opts = [
      tracker_settings: %{api_key: "test-only", endpoint: "https://unused.invalid"},
      request_fun: fn payload, _ ->
        {nodes, page} =
          if payload["variables"]["after"] == nil,
            do: {[comment(b)], %{"hasNextPage" => true, "endCursor" => "page2"}},
            else: {[comment(a)], %{"hasNextPage" => false}}

        {:ok,
         %{
           status: 200,
           body: %{
             "data" => %{"issue" => %{"comments" => %{"nodes" => nodes, "pageInfo" => page}}}
           }
         }}
      end
    ]

    assert {:ok, ^b} = Client.fetch_failure_record(%Issue{id: "test"}, opts)

    bad =
      Keyword.put(opts, :request_fun, fn _, _ ->
        {:ok, %{status: 200, body: %{"errors" => [%{"message" => "unknown"}], "data" => nil}}}
      end)

    assert {:error, :failure_record_unconfirmed} =
             Client.fetch_failure_record(%Issue{id: "test"}, bad)
  end
end
