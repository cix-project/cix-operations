base = "/home/user/src/cix-approved-migration"
root = base <> "/runtime-cix245-v1"
candidate = base <> "/cix245-compatibility-candidate"
Code.prepend_paths(Path.wildcard(root <> "/lib/*/ebin"))
Code.prepend_path(root <> "/overlay/ebin")
Code.compiler_options(ignore_module_conflict: true)
"1.19.5" = System.version()
"16.4" = to_string(:erlang.system_info(:version))
hash = fn bytes -> :crypto.hash(:sha256, bytes) |> Base.encode16(case: :lower) end
review = Jason.decode!(File.read!(candidate <> "/review-manifest.json"))
old = Jason.decode!(File.read!(root <> "/overlay/beam-manifest.json"))
changed = Enum.map(review["source_units"], fn source ->
  path = candidate <> "/" <> source["path"]
  true = hash.(File.read!(path)) == source["sha256"]
  modules = Enum.map(Code.compile_file(path), fn {module, beam} ->
    name = Atom.to_string(module)
    true = String.starts_with?(name, "Elixir.SymphonyElixir.")
    relative = "overlay/ebin/" <> name <> ".beam"
    File.write!(root <> "/" <> relative, beam)
    %{"module" => name, "path" => relative, "sha256" => hash.(beam)}
  end)
  %{"source" => "elixir/" <> source["path"], "source_sha256" => source["sha256"], "modules" => modules}
end)
names = MapSet.new(changed, & &1["source"])
units = Enum.reject(old["units"], &MapSet.member?(names, &1["source"])) ++ changed
manifest = Map.merge(old, %{"units" => units, "compatibility_patch_sha256" => review["patch_sha256"], "status" => "DERIVED_NOT_ACTIVATED", "tests_replayed" => false, "live_tracker" => false})
File.write!(root <> "/overlay/beam-manifest.json", Jason.encode!(manifest, pretty: true) <> "\n")
IO.puts("CIX245_FOUR_UNIT_ARTIFACT_DERIVED_NO_APP_START")
