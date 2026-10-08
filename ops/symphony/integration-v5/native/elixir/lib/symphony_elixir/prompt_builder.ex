defmodule SymphonyElixir.PromptBuilder do
  @moduledoc """
  Builds agent prompts from normalized tracker work item data.
  """

  alias SymphonyElixir.{Config, Workflow}

  @render_opts [strict_variables: true, strict_filters: true]

  @spec build_prompt(SymphonyElixir.Tracker.Issue.t(), keyword()) :: String.t()
  def build_prompt(issue, opts \\ []) do
    template =
      Workflow.current()
      |> prompt_template!()
      |> parse_template!()

    rendered =
      template
      |> Solid.render!(
        %{
          "attempt" => Keyword.get(opts, :attempt),
          "issue" => issue |> Map.from_struct() |> to_solid_map()
        },
        @render_opts
      )
      |> IO.iodata_to_binary()

    session_title(issue) <> "\n\n" <> rendered
  end

  @spec session_title(SymphonyElixir.Tracker.Issue.t()) :: String.t()
  def session_title(issue) do
    title = clean_title(issue.title || "")

    case Regex.run(~r/^Specialist:[ \t]*([^\r\n]*\S)[ \t]*$/m, issue.description || "", capture: :all_but_first) do
      [specialist] ->
        specialist = String.trim(specialist)
        prefix = specialist <> " — "
        task_title = clean_task_title(title, specialist)
        prefix <> task_title

      _ ->
        case String.split(title, " — ", parts: 2) do
          [specialist, task_title] ->
            specialist <> " — " <> clean_task_title(task_title, specialist)

          _ ->
            title
        end
    end
  end

  defp clean_title(title) do
    trimmed = String.trim(title)
    cleaned = Regex.replace(~r/^(?:Issue:\s*|Title:\s*|CIX-\d+(?=$|[\s:—-])\s*[:—-]?\s*)/iu, trimmed, "")
    if cleaned == trimmed, do: trimmed, else: clean_title(cleaned)
  end

  defp clean_task_title(title, specialist) do
    cleaned = title |> clean_title() |> strip_specialist_prefix(specialist)
    if cleaned == title, do: cleaned, else: clean_task_title(cleaned, specialist)
  end

  defp strip_specialist_prefix(title, specialist) do
    pattern = ~r/^#{Regex.escape(specialist)}\s*(?:—|:|-)\s*/iu
    stripped = Regex.replace(pattern, title, "")
    if stripped == title, do: title, else: strip_specialist_prefix(stripped, specialist)
  end

  defp prompt_template!({:ok, %{prompt_template: prompt}}), do: default_prompt(prompt)

  defp prompt_template!({:error, reason}) do
    raise RuntimeError, "workflow_unavailable: #{inspect(reason)}"
  end

  defp parse_template!(prompt) when is_binary(prompt) do
    Solid.parse!(prompt)
  rescue
    error ->
      reraise %RuntimeError{
                message: "template_parse_error: #{Exception.message(error)} template=#{inspect(prompt)}"
              },
              __STACKTRACE__
  end

  defp to_solid_map(map) when is_map(map) do
    Map.new(map, fn {key, value} -> {to_string(key), to_solid_value(value)} end)
  end

  defp to_solid_value(%DateTime{} = value), do: DateTime.to_iso8601(value)
  defp to_solid_value(%NaiveDateTime{} = value), do: NaiveDateTime.to_iso8601(value)
  defp to_solid_value(%Date{} = value), do: Date.to_iso8601(value)
  defp to_solid_value(%Time{} = value), do: Time.to_iso8601(value)
  defp to_solid_value(%_{} = value), do: value |> Map.from_struct() |> to_solid_map()
  defp to_solid_value(value) when is_map(value), do: to_solid_map(value)
  defp to_solid_value(value) when is_list(value), do: Enum.map(value, &to_solid_value/1)
  defp to_solid_value(value), do: value

  defp default_prompt(prompt) when is_binary(prompt) do
    if String.trim(prompt) == "" do
      Config.workflow_prompt()
    else
      prompt
    end
  end
end
