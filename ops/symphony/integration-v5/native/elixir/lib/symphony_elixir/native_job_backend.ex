defmodule SymphonyElixir.NativeJobBackend do
  @moduledoc """
  Trusted manager adapter for the one-shot C launch/close/collect primitive.
  A boot-bound, root-custodied containment qualification and actual issue plan
  are required BEFORE creating a leaf. No installation/profile is inferred.
  Local cgroup emptiness never resolves an unknown provider mutation.
  """
  @behaviour SymphonyElixir.JobBackend
  import Bitwise
  @local_kinds [:hook, :sdk]


  def startup_check do
    case Application.get_env(:symphony_elixir, :native_job_backend) do
      config when is_map(config) ->
        with :ok <- qualified(config), {:ok, names} <- File.ls(config.registry_root),
             true <- Enum.all?(names, fn name ->
               directory = Path.join(config.registry_root, name)
               with true <- Regex.match?(~r/\A[0-9a-f]{64}\z/, name),
                    {:ok, "closed"} <- File.read(Path.join(directory, "state")),
                    {:ok, bytes} <- File.read(Path.join(directory, "settled.json")),
                    {:ok, proof} <- Jason.decode(bytes),
                    true <- proof["os_reaped"] == true and proof["unknown_external_effects"] == false do
                 true
               else
                 _ -> false
               end
             end) do
          :ok
        else
          _ -> {:error, :existing_job_custody_requires_owner_reconciliation}
        end
      _ -> {:error, :native_backend_not_configured}
    end
  rescue
    _ -> {:error, :native_startup_custody_unknown}
  end

  def prepare(issue, generation) do
    with config when is_map(config) <- Application.get_env(:symphony_elixir, :native_job_backend),
         :ok <- qualified(config),
         {:ok, plan} <- config.plan_resolver.resolve(issue, generation),
         :ok <- plan_valid(plan, issue, generation),
         leaf_id <- sha(issue.id <> ":" <> generation),
         registry <- Path.join(config.registry_root, leaf_id),
         leaf <- Path.join(config.cgroup_parent, "job-" <> leaf_id),
         false <- File.exists?(registry),
         false <- File.exists?(leaf),
         :ok <- File.mkdir(registry), :ok <- File.chmod(registry, 0o700),
         :ok <- File.mkdir(leaf),
         binding <- %{registry: registry, leaf: leaf, generation: generation,
                      config: config, plan: plan, frozen_receiver_binding: plan["frozen_receiver_binding"]},
         :ok <- retained(binding, "plan.json", Jason.encode!(plan)),
         {:ok, "OK\n"} <- primitive(binding, "init", [plan["cpu_max"], plan["memory_max"], plan["swap_max"], plan["pids_max"], Integer.to_string(plan["expires_epoch_ms"])]) do
      {:ok, binding}
    else
      why -> {:error, {:native_plan_or_boundary_unqualified, why}}
    end
  rescue
    e -> {:error, {:native_prepare_failed_retained, Exception.message(e)}}
  end

  def reserve(launch) do
    with :ok <- current(launch.binding),
         {:ok, "open"} <- File.read(Path.join(launch.binding.registry, "state")) do
      retained(launch.binding, "reserve-" <> launch.id,
               Jason.encode!(%{"id" => launch.id, "kind" => Atom.to_string(launch.kind), "generation" => launch.generation}))
    else
      _ -> {:error, :native_generation_closed_or_changed}
    end
  end

  def command(%{kind: kind} = launch, executable, arguments) when kind in @local_kinds do
    with :ok <- current(launch.binding),
         :ok <- validate_executable(kind, executable, launch.binding.config),
         true <- Enum.all?(arguments, &(is_binary(&1) and !String.contains?(&1, <<0>>))),
         true <- !String.contains?(executable, <<0>>),
         prefix <- launch.binding.config.launcher_prefix,
         true <- is_list(prefix) and prefix != [],
         argv <- prefix ++ [executable | arguments],
         true <- Enum.all?(argv, &is_binary/1),
         :ok <- retained(launch.binding, "argv-" <> launch.id, Enum.join(argv, <<0>>) <> <<0>>) do
      {:ok, launch.binding.config.shim_path, primitive_arguments(launch.binding, "exec", [launch.id])}
    else
      _ -> {:error, :native_command_binding_invalid}
    end
  end
  def command(_, _, _), do: {:error, :nonlocal_launch_kind}

  @doc false
  def validate_executable(kind, executable, config) do
    with true <- is_binary(executable) and Path.type(executable) == :absolute,
         true <- !String.contains?(executable, <<0>>) do
      if kind == :hook do
        with true <- executable == config.hook_shell_path,
             {:ok, bytes} <- File.read(executable),
             true <- sha(bytes) == config.hook_shell_sha256 do
          :ok
        else
          _ -> {:error, :trusted_hook_shell_binding_changed}
        end
      else
        :ok
      end
    else
      _ -> {:error, :native_command_requires_absolute_executable}
    end
  rescue
    _ -> {:error, :trusted_executable_binding_unconfirmed}
  end

  def close_launches(binding) do
    # Same kernel flock as pre-exec; durable closed precedes kill and empty proof.
    case primitive(binding, "close", []) do
      {:ok, "OK\n"} -> :ok
      why -> {:error, {:native_close_unconfirmed, why}}
    end
  end

  def collect(context, launches) do
    binding = context.binding
    with :ok <- current(binding),
         :ok <- exact_registry(binding, launches),
         false <- remote_unknown?(binding, launches),
         false <- trusted_operations_unknown?(binding),
         {:ok, bytes} <- primitive(binding, "collect", []),
         {:ok, proof} <- Jason.decode(bytes),
         true <- proof["real_cgroup"] == true and proof["closed_leaf_empty"] == true,
         true <- proof["registered_births_gone"] == true and proof["generation"] == context.generation do
      qualified_proof = Map.merge(proof, %{"os_reaped" => true, "complete_local_registry" => true,
        "unknown_external_effects" => false, "boot_id" => binding.config.boot_id,
        "qualification_sha256" => binding.config.qualification_sha256})
      case retained(binding, "settled.json", Jason.encode!(qualified_proof)) do
        :ok -> {:ok, qualified_proof}
        {:error, :eexist} ->
          with {:ok, bytes} <- File.read(Path.join(binding.registry, "settled.json")),
               true <- bytes == Jason.encode!(qualified_proof), do: {:ok, qualified_proof}
        why -> {:error, {:settled_proof_not_retained, why}}
      end
    else
      why -> {:error, {:native_collector_or_external_disposition_unconfirmed, why}}
    end
  end

  def remote_intent(launch, tool, arguments) do
    with :ok <- current(launch.binding),
         {:ok, "open"} <- File.read(Path.join(launch.binding.registry, "state")) do
      retained(launch.binding, "remote-" <> launch.id <> ".intent",
        Jason.encode!(%{"generation" => launch.generation, "id" => launch.id,
                       "tool" => tool, "arguments_sha256" => sha(:erlang.term_to_binary(arguments))}))
    else
      _ -> {:error, :remote_generation_closed_or_unqualified}
    end
  end

  def remote_result(launch, result) do
    # The trusted adapter must supply an authoritative disposition; success flags
    # from the worker/provider response alone are never a receiving proof.
    with :ok <- current(launch.binding),
         resolver when is_atom(resolver) <- launch.binding.config.remote_disposition,
         {:resolved, identity, evidence} <- resolver.reconcile(launch, result),
         true <- is_binary(identity) and is_binary(evidence),
         true <- Regex.match?(~r/\A[0-9a-f]{64}\z/, evidence),
         :ok <- retained(launch.binding, "remote-" <> launch.id <> ".resolved",
                    Jason.encode!(%{"generation" => launch.generation, "id" => launch.id,
                                   "identity" => identity, "evidence_sha256" => evidence})) do
      :ok
    else
      _ -> {:error, :remote_effect_unknown}
    end
  rescue
    _ -> {:error, :remote_effect_unknown}
  end

  defp remote_unknown?(binding, launches) do
    Enum.any?(launches, fn {id, value} ->
      value.kind == :provider and
        (File.exists?(Path.join(binding.registry, "remote-" <> id <> ".intent")) and
         !File.exists?(Path.join(binding.registry, "remote-" <> id <> ".resolved")))
    end)
  end

  defp exact_registry(binding, launches) do
    with {:ok, files} <- File.ls(binding.registry),
         reserved <- files |> Enum.filter(&String.starts_with?(&1, "reserve-")) |> Enum.map(&String.replace_prefix(&1, "reserve-", "")) |> MapSet.new(),
         true <- reserved == MapSet.new(Map.keys(launches)),
         true <- Enum.all?(files, fn file ->
           if String.starts_with?(file, ["pid-", "argv-"]) do
             id = String.split(file, "-", parts: 2) |> List.last()
             match?(%{kind: kind} when kind in @local_kinds, launches[id])
           else
             true
           end
         end) do
      :ok
    else
      _ -> {:error, :incomplete_or_changed_local_registry}
    end
  end

  defp plan_valid(plan, issue, generation) do
    with true <- plan["issue_id"] == issue.id and plan["generation"] == generation,
         true <- is_binary(plan["claim_id"]) and plan["claim_id"] != "",
         true <- is_binary(plan["actor_id"]) and plan["actor_id"] != "",
         true <- is_binary(plan["allocation_id"]) and plan["allocation_id"] != "",
         expires when is_integer(expires) <- plan["expires_epoch_ms"],
         true <- System.system_time(:millisecond) < expires,
         true <- is_binary(plan["cpu_max"]) and Regex.match?(~r/\A[1-9][0-9]* [1-9][0-9]*\z/, plan["cpu_max"]),
         true <- Enum.all?(~w(memory_max pids_max), &(is_binary(plan[&1]) and Regex.match?(~r/\A[1-9][0-9]*\z/, plan[&1]))),
         true <- is_binary(plan["swap_max"]) and Regex.match?(~r/\A[0-9]+\z/, plan["swap_max"]),
         true <- is_map(plan["frozen_receiver_binding"]) do
      :ok
    else
      _ -> {:error, :actual_issue_resource_actor_claim_unbound}
    end
  end

  defp current(binding) do
    with :ok <- qualified(binding.config),
         :ok <- plan_valid(binding.plan, %{id: binding.plan["issue_id"]}, binding.generation),
         {:ok, bytes} <- File.read(Path.join(binding.registry, "plan.json")),
         true <- bytes == Jason.encode!(binding.plan) do
      :ok
    else
      _ -> {:error, :current_native_binding_changed_or_expired}
    end
  end

  defp qualified(config) do
    with {:ok, stat} <- File.lstat(config.qualification_path),
         true <- stat.type == :regular and stat.uid == 0 and (stat.mode &&& 0o022) == 0,
         {:ok, bytes} <- File.read(config.qualification_path),
         true <- sha(bytes) == config.qualification_sha256,
         {:ok, certificate} <- Jason.decode(bytes),
         {:ok, boot} <- File.read("/proc/sys/kernel/random/boot_id"),
         true <- String.trim(boot) == config.boot_id and certificate["boot_id"] == config.boot_id,
         {:ok, cgroup} <- File.read("/proc/self/cgroup"),
         true <- String.trim(cgroup) == "0::" <> config.manager_cgroup,
         true <- certificate["manager_cgroup"] == config.manager_cgroup,
         true <- certificate["cgroup_parent"] == config.cgroup_parent,
         {:ok, shim} <- File.read(config.shim_path),
         true <- sha(shim) == config.shim_sha256 and certificate["shim_sha256"] == config.shim_sha256,
         true <- certificate["launcher_prefix_sha256"] == sha(:erlang.term_to_binary(config.launcher_prefix)),
         {:ok, hook_shell} <- File.read(config.hook_shell_path),
         true <- sha(hook_shell) == config.hook_shell_sha256 and certificate["hook_shell_sha256"] == config.hook_shell_sha256,
         true <- certificate["hook_shell_path"] == config.hook_shell_path,
         {:ok, sdk_binding} <- File.read(config.sdk_binding_path),
         true <- sha(sdk_binding) == config.sdk_binding_sha256,
         true <- certificate["sdk_binding_sha256"] == config.sdk_binding_sha256,
         true <- certificate["launch_tree_coverage"] == "sdk-and-local-tools",
         true <- certificate["all_external_tools_journaled"] == true,
         true <- Enum.all?(~w(registry_hidden_from_jobs cgroup_escape_denied host_process_signal_denied host_launch_channels_denied), &(certificate[&1] == true)),
         receipt when is_binary(receipt) <- certificate["local_escape_test_receipt_sha256"],
         true <- Regex.match?(~r/\A[0-9a-f]{64}\z/, receipt) do
      :ok
    else
      _ -> {:error, :actual_boot_os_sdk_containment_not_qualified}
    end
  rescue
    _ -> {:error, :actual_boot_os_sdk_containment_not_qualified}
  end

  defp primitive(binding, operation, extra) do
    id = Base.encode16(:crypto.strong_rand_bytes(16), case: :lower)
    name = "trusted-op-" <> id
    intent = %{"generation" => binding.generation, "operation" => operation, "status" => "pending"}
    with :ok <- retained(binding, name <> ".intent", Jason.encode!(intent)) do
      result = run_primitive_unlinked(binding, operation, extra)
      outcome = %{"generation" => binding.generation, "operation" => operation,
                  "status" => if(match?({:ok, _}, result), do: "received", else: "unknown")}
      case retained(binding, name <> ".result", Jason.encode!(outcome)) do
        :ok -> result
        why -> {:error, {:trusted_primitive_outcome_not_retained, why}}
      end
    else
      why -> {:error, {:trusted_primitive_intent_not_retained, why}}
    end
  rescue
    _ -> {:error, :trusted_primitive_intent_or_outcome_unknown}
  end

  defp run_primitive_unlinked(binding, operation, extra) do
    parent = self()
    tag = make_ref()
    {pid, monitor} = spawn_monitor(fn ->
      result = System.cmd(binding.config.shim_path, primitive_arguments(binding, operation, extra), stderr_to_stdout: true)
      send(parent, {tag, result})
    end)
    receive do
      {^tag, {bytes, 0}} -> Process.demonitor(monitor, [:flush]); {:ok, bytes}
      {^tag, {_bytes, _status}} -> Process.demonitor(monitor, [:flush]); {:error, :trusted_primitive_nonzero_unknown}
      {:DOWN, ^monitor, :process, ^pid, _reason} -> {:error, :trusted_primitive_worker_exit_unknown}
    after
      5_000 ->
        Process.exit(pid, :kill)
        receive do {:DOWN, ^monitor, :process, ^pid, _reason} -> :ok after 500 -> :ok end
        Process.demonitor(monitor, [:flush])
        {:error, :trusted_primitive_timeout_unknown}
    end
  rescue
    _ -> {:error, :trusted_primitive_start_unknown}
  end

  defp trusted_operations_unknown?(binding) do
    with {:ok, names} <- File.ls(binding.registry) do
      Enum.any?(names, fn name ->
        if String.starts_with?(name, "trusted-op-") and String.ends_with?(name, ".intent") do
          result_name = String.replace_suffix(name, ".intent", ".result")
          with {:ok, bytes} <- File.read(Path.join(binding.registry, result_name)),
               {:ok, outcome} <- Jason.decode(bytes),
               true <- outcome["generation"] == binding.generation and outcome["status"] == "received" do
            false
          else
            _ -> true
          end
        else
          false
        end
      end)
    else
      _ -> true
    end
  end
  defp primitive_arguments(binding, op, extra), do: [binding.registry, binding.leaf, binding.generation, binding.config.manager_cgroup, op | extra]
  defp retained(binding, name, bytes) do
    case File.open(Path.join(binding.registry, name), [:write, :exclusive, :binary]) do
      {:ok, file} ->
        try do
          with :ok <- IO.binwrite(file, bytes), :ok <- :file.sync(file), do: :ok
        after
          File.close(file)
        end
      why -> why
    end
  end
  defp sha(bytes), do: Base.encode16(:crypto.hash(:sha256, bytes), case: :lower)
end
