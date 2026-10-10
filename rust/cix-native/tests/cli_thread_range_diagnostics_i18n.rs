//! Two localized thread-range diagnostics; unrelated accepted suites remain separate.
use std::{
    io::Read,
    path::PathBuf,
    process::{Child, Command, Output, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const MAX_CAPTURE: u64 = 65_536;
struct Reap(Child);
impl Drop for Reap {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

fn run_cix(arguments: &[&str], locale: Option<&str>, lc_all: &str, hold_stdin: bool) -> Output {
    let mut command = Command::new(env!("CARGO_BIN_EXE_cix"));
    command.args(arguments)
        .stdin(if hold_stdin { Stdio::piped() } else { Stdio::null() })
        .stdout(Stdio::piped()).stderr(Stdio::piped());
    for name in [
        "LANGUAGE", "LANG", "LC_ALL", "LC_ADDRESS", "LC_COLLATE", "LC_CTYPE",
        "LC_IDENTIFICATION", "LC_MEASUREMENT", "LC_MESSAGES", "LC_MONETARY",
        "LC_NAME", "LC_NUMERIC", "LC_PAPER", "LC_TELEPHONE", "LC_TIME", "CIX_LOCALE",
    ] {
        command.env_remove(name);
    }
    command.env("LC_ALL", lc_all).env("LC_MESSAGES", "C").env("LANG", "C");
    if let Some(locale) = locale { command.env("CIX_LOCALE", locale); }
    let mut child = Reap(command.spawn().expect("start exact candidate cix"));
    // Retain child.stdin without writing or closing it until exit. Reading it
    // would block, so the five-second exit proves validation precedes that read.
    if hold_stdin { assert!(child.0.stdin.is_some()); }
    let stdout = child.0.stdout.take().expect("piped stdout");
    let stderr = child.0.stderr.take().expect("piped stderr");
    let out_reader = thread::spawn(move || {
        let mut captured = Vec::new();
        stdout.take(MAX_CAPTURE + 1).read_to_end(&mut captured).map(|_| captured)
    });
    let err_reader = thread::spawn(move || {
        let mut captured = Vec::new();
        stderr.take(MAX_CAPTURE + 1).read_to_end(&mut captured).map(|_| captured)
    });
    let deadline = Instant::now() + Duration::from_secs(5);
    let (status, timed_out) = loop {
        if let Some(status) = child.0.try_wait().expect("poll cix") {
            break (status, false);
        }
        if Instant::now() >= deadline {
            let _ = child.0.kill();
            break (child.0.wait().expect("reap timed-out cix"), true);
        }
        thread::sleep(Duration::from_millis(10));
    };
    drop(child.0.stdin.take());
    let stdout = out_reader.join().expect("stdout reader").expect("read stdout");
    let stderr = err_reader.join().expect("stderr reader").expect("read stderr");
    assert!(!timed_out, "cix exceeded five-second child bound");
    assert!(stdout.len() <= MAX_CAPTURE as usize, "stdout exceeded capture cap");
    assert!(stderr.len() <= MAX_CAPTURE as usize, "stderr exceeded capture cap");
    Output { status, stdout, stderr }
}

fn rejected(output: Output, expected: &[u8]) {
    assert_eq!(output.status.code(), Some(2));
    assert!(output.stdout.is_empty(), "rejected options wrote stdout");
    assert_eq!(output.stderr, expected);
}

fn absent_paths(label: &str) -> (PathBuf, PathBuf) {
    let nonce = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
    let root = std::env::temp_dir();
    let base = format!("cix-thread-range-diagnostics-{}-{nonce}-{label}-résumé-{{literal}}",
                       std::process::id());
    let input = root.join(format!("{base}.missing"));
    let provider = root.join(format!("{base}.providers"));
    assert!(input.is_absolute() && provider.is_absolute());
    assert!(!input.exists() && !provider.exists(), "fixtures must remain absent");
    (input, provider)
}

#[test]
fn zero_threads_preserve_process_and_parse_contract() {
    let expected = b"cix: --threads must be positive\n";
    for (locale, lc_all) in [(None, "C"), (None, "POSIX"), (Some("fr_FR.UTF-8"), "C")] {
        rejected(run_cix(&[
            "--threads", "0", "--memory", "64MiB", "-c", "-",
        ], locale, lc_all, true), expected);
    }
    rejected(run_cix(&[
        "--threads", "0", "--parallelism", "invalid", "--memory", "64MiB", "-c", "-",
    ], None, "C", true), expected);
    let (input, provider) = absent_paths("zero");
    rejected(run_cix(&[
        "--threads", "0", "--private-library-dir", provider.to_str().unwrap(),
        "--memory", "64MiB", "-c", "--", input.to_str().unwrap(),
    ], Some("fr_FR.UTF-8"), "C", false), expected);
    assert!(!input.exists() && !provider.exists());
    assert!(!PathBuf::from(format!("{}.cix", input.display())).exists());
    let named_output = PathBuf::from(format!("{}.output", input.display()));
    assert!(!named_output.exists());
    rejected(run_cix(&[
        "--threads", "0", "-c", "-o", named_output.to_str().unwrap(), "-",
    ], None, "C", true),
        b"cix: -c conflicts with a named --output; use -o - for standard output\n");
    assert!(!named_output.exists());
    let output = run_cix(&["--threads", "0", "--help"], Some("fr_FR.UTF-8"), "C", true);
    assert_eq!(output.status.code(), Some(0));
    assert!(output.stderr.is_empty());
    let stdout = String::from_utf8(output.stdout).expect("UTF-8 help");
    assert!(stdout.starts_with("CIX (pronounced six)"));
    assert!(stdout.contains("--threads N"));
    assert!(stdout.ends_with('\n'));
}

#[test]
fn excess_threads_preserve_process_and_validation_contract() {
    let expected = b"cix: --threads is limited to 20 workers\n";
    for (locale, lc_all) in [(None, "C"), (None, "POSIX"), (Some("fr_FR.UTF-8"), "C")] {
        rejected(run_cix(&[
            "--threads", "21", "--memory", "64MiB", "-c", "-",
        ], locale, lc_all, true), expected);
    }
    rejected(run_cix(&[
        "--threads", "21", "--parallelism", "invalid", "--memory", "64MiB", "-c", "-",
    ], None, "C", true), b"cix: --parallelism accepts blocks or candidates\n");
    let (input, provider) = absent_paths("excess");
    rejected(run_cix(&[
        "--threads", "21", "--private-library-dir", provider.to_str().unwrap(),
        "--memory", "64MiB", "-c", "--", input.to_str().unwrap(),
    ], Some("fr_FR.UTF-8"), "C", false), expected);
    assert!(!input.exists() && !provider.exists());
    assert!(!PathBuf::from(format!("{}.cix", input.display())).exists());
    rejected(run_cix(&[
        "--threads", "21", "--output-format", "gzip", "--memory", "64MiB", "-c", "-",
    ], None, "C", true),
        b"cix: standard formats conflict with CIX container, route, backend, portfolio, stream, history, block, profile, parallelism, or thread overrides\n");
    let output = run_cix(&["--threads", "21", "--version"], Some("fr_FR.UTF-8"), "C", true);
    assert_eq!(output.status.code(), Some(0));
    assert!(output.stderr.is_empty());
    assert_eq!(output.stdout, format!(
        "cix-native {} (CIXG1/CIXG2/CIXM6/CIXF1/CIXB1/CIXZ1)\n",
        env!("CARGO_PKG_VERSION")
    ).into_bytes());
}
