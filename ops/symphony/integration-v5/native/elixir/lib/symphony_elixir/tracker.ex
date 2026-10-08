defmodule SymphonyElixir.Tracker do
  @moduledoc """
  Adapter boundary for issue tracker reads and provider-native agent tools.

  The orchestrator only depends on the read callbacks. Agent-side mutations stay
  behind optional provider-native tools so tracker-specific capabilities do not
  leak into scheduler policy.
  """

  alias SymphonyElixir.Config
  alias SymphonyElixir.Tracker.Issue

  @adapters %{
    "asana" => SymphonyElixir.Asana.Adapter,
    "github" => SymphonyElixir.GitHub.Adapter,
    "gitlab" => SymphonyElixir.GitLab.Adapter,
    "jira" => SymphonyElixir.Jira.Adapter,
    "linear" => SymphonyElixir.Linear.Adapter,
    "memory" => SymphonyElixir.Tracker.Memory
  }

  @callback fetch_issues_by_states([String.t()]) :: {:ok, [Issue.t()]} | {:error, term()}
  @callback fetch_issues_by_ids([String.t()]) :: {:ok, [Issue.t()]} | {:error, term()}
  @callback agent_tool_specs() :: [map()]
  @callback execute_agent_tool(String.t(), term(), keyword()) :: map()
  @callback secret_environment_names(map()) :: [String.t()]
  @callback validate_config(map()) :: :ok | {:error, term()}
  @callback fetch_failure_record(Issue.t(), keyword()) :: {:ok, map()} | {:error, term()}
  @callback persist_failure_record(Issue.t(), map(), keyword()) :: {:ok, map()} | {:error, term()}

  @optional_callbacks agent_tool_specs: 0,
                      execute_agent_tool: 3,
                      validate_config: 1,
                      persist_failure_record: 3,
                      fetch_failure_record: 2

  @spec bind_failure_authority() :: map() | nil
  def bind_failure_authority do
    settings = Config.settings!().tracker

    if Map.get(Config.settings!().agent, :failure_isolation_enabled, false) do
      %{
        adapter: adapter(),
        client:
          if(settings.kind == "linear",
            do:
              Application.get_env(
                :symphony_elixir,
                :linear_client_module,
                SymphonyElixir.Linear.Client
              ),
            else: adapter()
          ),
        identity: failure_authority_identity(settings),
        context: Map.get(Config.settings!().agent, :failure_isolation_context)
      }
    end
  end

  @spec fetch_failure_record(Issue.t(), map()) :: {:ok, map()} | {:error, term()}
  def fetch_failure_record(issue, binding) do
    with :ok <- failure_authority_available(binding) do
      binding.adapter.fetch_failure_record(issue, failure_options(binding))
    end
  end

  @spec persist_failure_record(Issue.t(), map(), map(), map()) :: {:ok, map()} | {:error, term()}
  def persist_failure_record(issue, record, expected, binding) do
    with :ok <- failure_authority_available(binding) do
      binding.adapter.persist_failure_record(
        issue,
        record,
        Keyword.put(failure_options(binding), :expected_failure_record, expected)
      )
    end
  end

  defp failure_authority_available(%{
         adapter: adapter,
         client: client,
         identity: identity,
         context: context
       }) do
    cond do
      not is_binary(context) or byte_size(context) not in 1..128 ->
        {:error, :missing_failure_isolation_context}

      Map.get(Config.settings!().agent, :failure_isolation_context) != context ->
        {:error, :tracker_authority_changed}

      failure_authority_identity(Config.settings!().tracker) != identity ->
        {:error, :tracker_authority_changed}

      not Code.ensure_loaded?(client) or not function_exported?(client, :fetch_failure_record, 2) or
          not function_exported?(client, :persist_failure_record, 3) ->
        {:error, :durable_failure_persistence_unsupported}

      not Code.ensure_loaded?(adapter) or
        not function_exported?(adapter, :fetch_failure_record, 2) or
          not function_exported?(adapter, :persist_failure_record, 3) ->
        {:error, :durable_failure_persistence_unsupported}

      true ->
        :ok
    end
  end

  defp failure_authority_available(_binding),
    do: {:error, :durable_failure_persistence_unsupported}

  defp failure_options(binding),
    do: Keyword.put(Map.to_list(binding), :tracker_settings, Config.settings!().tracker)

  defp failure_authority_identity(settings) do
    scope =
      Map.take(settings, [
        :kind,
        :endpoint,
        :project_slug,
        :assignee,
        :required_labels,
        :active_states,
        :terminal_states
      ])

    generation =
      :crypto.hash(:sha256, :erlang.term_to_binary(Map.get(settings, :api_key)))
      |> Base.encode16(case: :lower)

    Map.put(scope, :credential_generation, generation)
  end

  @spec fetch_issues_by_states([String.t()]) :: {:ok, [Issue.t()]} | {:error, term()}
  def fetch_issues_by_states(states) do
    adapter().fetch_issues_by_states(states)
  end

  @spec fetch_issues_by_ids([String.t()]) :: {:ok, [Issue.t()]} | {:error, term()}
  def fetch_issues_by_ids(issue_ids) do
    adapter().fetch_issues_by_ids(issue_ids)
  end

  @doc """
  Captures the selected adapter and effective tracker settings for one
  app-server session so tool advertisement and execution cannot drift across a
  workflow reload.
  """
  @spec bind_agent_tools() :: map()
  def bind_agent_tools do
    tracker_settings = Config.settings!().tracker
    adapter = adapter_for_settings!(tracker_settings)

    %{
      adapter: adapter,
      tracker_settings: tracker_settings,
      tool_specs: adapter_agent_tool_specs(adapter),
      secret_environment_names: adapter_secret_environment_names(adapter, tracker_settings)
    }
  end

  @spec execute_bound_agent_tool(map(), String.t(), term(), keyword()) :: map()
  def execute_bound_agent_tool(
        %{adapter: adapter, tracker_settings: tracker_settings},
        tool,
        arguments,
        opts \\ []
      ) do
    execute_agent_tool_with_adapter(
      adapter,
      tool,
      arguments,
      Keyword.put(opts, :tracker_settings, tracker_settings)
    )
  end

  @spec validate_config(map()) :: :ok | {:error, term()}
  def validate_config(%{kind: kind} = tracker_settings) do
    with {:ok, adapter} <- adapter_for_kind(kind) do
      if Code.ensure_loaded?(adapter) and function_exported?(adapter, :validate_config, 1) do
        adapter.validate_config(tracker_settings)
      else
        :ok
      end
    end
  end

  @spec adapter() :: module()
  def adapter do
    Config.settings!().tracker
    |> adapter_for_settings!()
  end

  @spec adapter_for_kind(String.t()) :: {:ok, module()} | {:error, term()}
  def adapter_for_kind(kind) do
    case Map.fetch(@adapters, kind) do
      {:ok, adapter} -> {:ok, adapter}
      :error -> {:error, {:unsupported_tracker_kind, kind}}
    end
  end

  defp adapter_for_settings!(%{kind: kind}) do
    {:ok, adapter} = adapter_for_kind(kind)
    adapter
  end

  defp adapter_agent_tool_specs(adapter) do
    if Code.ensure_loaded?(adapter) and function_exported?(adapter, :agent_tool_specs, 0) do
      adapter.agent_tool_specs()
    else
      []
    end
  end

  defp execute_agent_tool_with_adapter(adapter, tool, arguments, opts) do
    if Code.ensure_loaded?(adapter) and function_exported?(adapter, :execute_agent_tool, 3) do
      adapter.execute_agent_tool(tool, arguments, opts)
    else
      unsupported_agent_tool_response(tool)
    end
  end

  defp adapter_secret_environment_names(adapter, tracker_settings) do
    adapter.secret_environment_names(tracker_settings)
  end

  defp unsupported_agent_tool_response(tool) do
    output =
      Jason.encode!(%{
        "error" => %{
          "message" => "Unsupported dynamic tool: #{inspect(tool)}.",
          "supportedTools" => []
        }
      })

    %{
      "success" => false,
      "output" => output,
      "contentItems" => [%{"type" => "inputText", "text" => output}]
    }
  end
end
