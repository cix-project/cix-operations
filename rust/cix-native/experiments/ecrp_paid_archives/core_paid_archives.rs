use cix_native::full_engine::{
    backend_provider::{BackendProvider, TrustedBackendPaths},
    catalogue::{self, Recipe},
    address_relations::HistoricalFrame,
    dispatch::{FullEngine, OperationLimits},
    selection::{self, NativeExecutor, ProviderConfig, SelectionLimits, SelectionProfile, TrialStatus},
};
use sha2::{Digest, Sha256};
use std::{fs, path::PathBuf, time::{Duration, Instant}};

fn root() -> PathBuf { PathBuf::from(std::env::var("CORE_QUALIFICATION_ROOT").unwrap()) }
fn paths() -> TrustedBackendPaths {
    // No PAQ provider is admitted by this DEFAULT, 2GB qualification. A
    // request for one fails explicitly rather than using a callback substitute.
    TrustedBackendPaths {
        cix: root().join("unconfigured-paq-worker"),
        paq_libraries: root().join("unconfigured-paq-libraries"),
        temporary_root: root().join("temp"),
    }
}
fn engine() -> FullEngine {
    FullEngine { backends: BackendProvider { paths: paths() }, images: None, spatial: None }
}
fn limits() -> OperationLimits {
    OperationLimits {
        memory_bytes: 1_800_000_000,
        output_bytes: 1 << 20,
        intermediate_bytes: 1 << 20,
        deadline: Some(Instant::now() + Duration::from_secs(120)),
        cancellation: None,
    }
}
fn hash(bytes: &[u8]) -> String { format!("{:x}", Sha256::digest(bytes)) }

#[test]
fn encode_six_paid_archives_and_actual_selector() {
    let original = fs::read(std::env::var("CORE_ORIGINAL_PATH").unwrap()).unwrap();
    assert_eq!(hash(&original), "6be6b41c51815ef250165f8b0f19499123edf7625b44680cc78352b2f7193fb5");
    let output = root().join("evidence/archives");
    fs::create_dir(&output).unwrap();
    let candidates = catalogue::catalog(&original).unwrap();
    let admitted = candidates.candidates.iter().filter(|candidate| matches!(
        candidate.recipe,
        Recipe::Address { family: HistoricalFrame::Relocated, paq: false, .. }
    )).collect::<Vec<_>>();
    assert_eq!(admitted.len(), 6);
    let mut rows = String::from("mode\tcomplete_bytes\tsha256\tencode_seconds\n");
    let mut sizes = Vec::new();
    for candidate in admitted {
        let Recipe::Address { mode, .. } = candidate.recipe else { unreachable!() };
        let start = Instant::now();
        let archive = engine().encode_candidate(candidate, &original, &limits()).unwrap();
        assert!(archive.starts_with(b"CIXB\x0a"));
        fs::write(output.join(format!("mode{mode}.cix")), &archive).unwrap();
        rows.push_str(&format!("{mode}\t{}\t{}\t{:.9}\n", archive.len(), hash(&archive), start.elapsed().as_secs_f64()));
        sizes.push((candidate.id.clone(), archive.len()));
    }
    fs::write(root().join("evidence/paid-archive-costs.tsv"), rows).unwrap();
    let start = Instant::now();
    let selected = selection::select_whole_input(
        &original,
        SelectionProfile::Default,
        SelectionLimits {
            memory_bytes: 1_800_000_000,
            workers: 1,
            temporary_bytes: 32 << 20,
            output_bytes: 1 << 20,
            intermediate_bytes: 1 << 20,
            deadline: Some(Instant::now() + Duration::from_secs(120)),
            cancellation: None,
        },
        NativeExecutor { providers: ProviderConfig { backends: paths(), jxl_bridge: None, spatial_bridge: None } },
    ).unwrap();
    let mut report = String::from("id\tstatus\tcomplete_bytes\treason\n");
    for trial in &selected.report.trials {
        report.push_str(&format!("{}\t{:?}\t{}\t{}\n", trial.id, trial.status, trial.archive_bytes.map(|v| v.to_string()).unwrap_or_default(), trial.reason.as_deref().unwrap_or("")));
    }
    for (id, bytes) in sizes {
        let trial = selected.report.trials.iter().find(|trial| trial.id == id).unwrap();
        assert!(matches!(trial.status, TrialStatus::Completed | TrialStatus::Selected));
        assert_eq!(trial.archive_bytes, Some(bytes));
    }
    assert!(selected.report.trials.iter().any(|trial| trial.id == "raw"));
    assert!(selected.report.trials.iter().any(|trial| trial.id == "native"));
    let minimum = selected.report.trials.iter().filter_map(|trial| trial.archive_bytes).min().unwrap();
    assert_eq!(selected.archive.len(), minimum);
    fs::write(output.join("selected.cix"), &selected.archive).unwrap();
    fs::write(root().join("evidence/selector-trials.tsv"), report).unwrap();
    fs::write(root().join("evidence/selector-summary.txt"), format!("selected={} bytes={} sha256={} elapsed_seconds={:.9}\n", selected.report.selected, selected.archive.len(), hash(&selected.archive), start.elapsed().as_secs_f64())).unwrap();
    fs::write(root().join("evidence/encoder-loader-maps.txt"), fs::read("/proc/self/maps").unwrap()).unwrap();
}

#[test]
fn independently_restore_one_paid_archive() {
    let path = PathBuf::from(std::env::var("CORE_ARCHIVE_PATH").unwrap());
    let archive = fs::read(&path).unwrap();
    let original = fs::read(std::env::var("CORE_ORIGINAL_PATH").unwrap()).unwrap();
    let restored = engine().decode(&archive, &limits()).unwrap();
    assert_eq!(restored, original);
    assert_eq!(hash(&restored), "6be6b41c51815ef250165f8b0f19499123edf7625b44680cc78352b2f7193fb5");
    let name = path.file_name().unwrap().to_str().unwrap();
    fs::write(root().join("evidence/archives").join(format!("{name}.restored")), &restored).unwrap();
    fs::write(root().join("evidence").join(format!("{name}.decoder-loader-maps.txt")), fs::read("/proc/self/maps").unwrap()).unwrap();
    println!("RESTORED {} bytes={} sha256={}", name, restored.len(), hash(&restored));
}
