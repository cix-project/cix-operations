//! Focused source for the catalog-backed frame-size warning.
//! Build and execution require a separately admitted exact candidate.
use std::process::{Command, Output, Stdio};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

fn missing_input_output(path: &str, cix_locale: Option<&str>, lc_all: &str) -> Output {
    let mut command = Command::new(env!("CARGO_BIN_EXE_cix"));
    command
        .args([
            "--format", "cixg1", "--route", "raw",
            "--block-size", "128KiB", "--memory", "64MiB",
            "--threads", "1", "-c", "--", path,
        ])
        .env("LC_ALL", lc_all)
        .env("LC_MESSAGES", "C")
        .env("LANG", "C")
        .env_remove("LANGUAGE")
        .env_remove("CIX_LOCALE")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if let Some(locale) = cix_locale {
        command.env("CIX_LOCALE", locale);
    }
    let mut child = command.spawn().expect("spawn the exact candidate CLI");
    let started = Instant::now();
    loop {
        if child.try_wait().expect("poll candidate CLI").is_some() {
            return child.wait_with_output().expect("collect candidate output");
        }
        if started.elapsed() >= Duration::from_secs(5) {
            let _ = child.kill();
            let _ = child.wait();
            panic!("block-limit diagnostic exceeded its five-second child deadline");
        }
        thread::sleep(Duration::from_millis(10));
    }
}

#[test]
fn block_limit_warning_keeps_english_and_process_contract() {
    let nonce = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
    let path = std::env::temp_dir().join(format!(
        "cix-block-limit-i18n-{}-{nonce}-résumé-{{detail}}.missing",
        std::process::id()
    ));
    assert!(path.is_absolute(), "the fixture path must be absolute");
    assert!(!path.exists(), "the selected fixture path must be absent");
    let display = path.to_str().expect("this focused fixture requires a UTF-8 temp path");
    // Bind the OS detail through the same std I/O error text used by engine::ioerr.
    let detail = std::fs::File::open(&path)
        .expect_err("fixture must reach the missing-file error")
        .to_string();
    let expected = format!(
        "cix: CIXG1 limits frames to 65536 bytes; effective block size is 65536 bytes\ncix: {display}: {detail}\ncix: 1 of 1 input files failed\n"
    );
    for (locale, lc_all) in [(None, "C"), (None, "POSIX"), (Some("zz-ZZ"), "C")] {
        let output = missing_input_output(display, locale, lc_all);
        assert_eq!(output.status.code(), Some(2));
        assert!(output.stdout.is_empty());
        assert_eq!(output.stderr, expected.as_bytes());
        assert!(!path.exists(), "the rejected input must remain absent");
    }
}
