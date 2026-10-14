defmodule SymphonyElixir.JobBackend do
  @moduledoc """
  Required trusted local backend contract. No default implementation can
  manufacture a qualified launch or promote scoped PID absence to whole-job
  proof. The concrete kernel/SDK launcher is a separate unfinished source edge.
  """
  @callback prepare(map(), String.t()) :: {:ok, map()} | {:error, term()}
  @callback reserve(map()) :: :ok | {:error, term()}
  @callback command(map(), String.t(), [String.t()]) :: {:ok, String.t(), [String.t()]} | {:error, term()}
  @callback close_launches(map()) :: :ok | {:error, term()}
  @callback collect(map(), map()) :: {:ok, map()} | {:error, term()}
  @callback remote_intent(map(), term(), term()) :: :ok | {:error, term()}
  @callback remote_result(map(), term()) :: :ok | {:error, term()}
end
