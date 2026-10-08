defmodule SymphonyElixir.SessionTitleTest do
  use SymphonyElixir.TestSupport

  test "normalizes display wrappers and duplicate specialist while retaining issue identity and prompt body" do
    issue = %Issue{id: "stable-id", identifier: "CIX-999", title: "Preserve history", description: "Specialist: Eli\nKeep exact tracking."}

    for title <- [
          "Title: CIX-999: Preserve history",
          "Issue: CIX-999 Title: Preserve history",
          "CIX-999 — Preserve history",
          "Eli — Preserve history",
          "Eli: CIX-999: Preserve history",
          "Eli — Title: Eli — CIX-999: Preserve history"
        ] do
      assert PromptBuilder.session_title(%{issue | title: title}) == "Eli — Preserve history"
    end

    write_workflow_file!(Workflow.workflow_file_path(), prompt: "Issue: {{ issue.identifier }}\nTitle: {{ issue.title }}")
    prompt = PromptBuilder.build_prompt(%{issue | title: "Title: CIX-999: Preserve history"})
    assert String.starts_with?(prompt, "Eli — Preserve history\n\n")
    assert prompt =~ "Issue: CIX-999"
    assert prompt =~ "Title: Title: CIX-999: Preserve history"
    assert issue.id == "stable-id"
    assert PromptBuilder.session_title(%{issue | title: "Investigate CIX-999 compatibility", description: nil}) == "Investigate CIX-999 compatibility"
    assert PromptBuilder.session_title(%{issue | description: "Specialist:   \nOther context"}) == "Preserve history"
  end

  test "supported thread name is acknowledged before turn and naming failure prevents turn" do
    root = Path.dirname(Workflow.workflow_file_path())
    workspace_root = Path.join(root, "workspaces")
    workspace = Path.join(workspace_root, "CIX-999")
    File.mkdir_p!(workspace)
    issue = %Issue{id: "stable-id", identifier: "CIX-999", title: "Title: CIX-999: Preserve history", description: "Specialist: Eli", state: "Todo"}

    for mode <- [:success, :unsupported] do
      trace = Path.join(root, "rpc-#{mode}.jsonl")
      stub = Path.join(root, "codex-#{mode}")
      response = if mode == :success, do: ~s({"id":4,"result":{}}), else: ~s({"id":4,"error":{"code":-32601}})

      File.write!(stub, """
      #!/bin/sh
      while IFS= read -r line; do
        printf '%s\\n' "$line" >> '#{trace}'
        case "$line" in
          *'"method":"initialize"'*) printf '%s\\n' '{"id":1,"result":{}}' ;;
          *'"method":"initialized"'*) ;;
          *'"method":"thread/start"'*) printf '%s\\n' '{"id":2,"result":{"thread":{"id":"title-thread"}}}' ;;
          *'"method":"thread/name/set"'*) printf '%s\\n' '#{response}' ;;
          *'"method":"turn/start"'*)
            printf '%s\\n' '{"id":3,"result":{"turn":{"id":"title-turn"}}}'
            printf '%s\\n' '{"method":"turn/completed"}'
            ;;
          *) exit 1 ;;
        esac
      done
      """)

      File.chmod!(stub, 0o755)
      write_workflow_file!(Workflow.workflow_file_path(), workspace_root: workspace_root, codex_command: "#{stub} app-server")
      result = AppServer.run(workspace, "Issue: CIX-999\nbounded test", issue)
      requests = trace |> File.read!() |> String.split("\n", trim: true) |> Enum.map(&Jason.decode!/1)
      name = Enum.find(requests, &(&1["method"] == "thread/name/set"))
      assert name["params"] == %{"threadId" => "title-thread", "name" => "Eli — Preserve history"}

      if mode == :success do
        assert {:ok, _} = result
        assert Enum.find_index(requests, &(&1["method"] == "thread/name/set")) < Enum.find_index(requests, &(&1["method"] == "turn/start"))
        turn = Enum.find(requests, &(&1["method"] == "turn/start"))
        refute Map.has_key?(turn["params"], "title")
        assert hd(turn["params"]["input"])["text"] =~ "Issue: CIX-999"
      else
        assert {:error, {:response_error, %{"code" => -32601}}} = result
        refute Enum.any?(requests, &(&1["method"] == "turn/start"))
      end
    end
  end
end
