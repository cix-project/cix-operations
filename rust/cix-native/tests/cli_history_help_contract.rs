use std::{
    io::Read,
    process::{Child, Command, Output, Stdio},
    thread,
    time::{Duration, Instant},
};
use cix_native::i18n::{definitions, Localizer, Message, ParameterKind, Value};

const MAX_CAPTURE: u64 = 65_536;
struct Reap(Child);
impl Drop for Reap {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

fn run_cix(arguments: &[&str]) -> Output {
    let mut command = Command::new(env!("CARGO_BIN_EXE_cix"));
    command.args(arguments).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    for name in [
        "LANGUAGE", "LANG", "LC_ALL", "LC_ADDRESS", "LC_COLLATE", "LC_CTYPE",
        "LC_IDENTIFICATION", "LC_MEASUREMENT", "LC_MESSAGES", "LC_MONETARY",
        "LC_NAME", "LC_NUMERIC", "LC_PAPER", "LC_TELEPHONE", "LC_TIME", "CIX_LOCALE",
    ] {
        command.env_remove(name);
    }
    command.env("LC_ALL", "C").env("LANG", "C").env("CIX_LOCALE", "C");
    let mut child = Reap(command.spawn().expect("start exact candidate cix"));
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
    let stdout = out_reader.join().expect("stdout reader").expect("read stdout");
    let stderr = err_reader.join().expect("stderr reader").expect("read stderr");
    assert!(!timed_out, "cix exceeded five-second child bound");
    assert!(stdout.len() <= MAX_CAPTURE as usize, "stdout exceeded capture cap");
    assert!(stderr.len() <= MAX_CAPTURE as usize, "stderr exceeded capture cap");
    Output { status, stdout, stderr }
}

#[test]
fn history_help_matches_english_definition_and_c_locale_cli_usage() {
    let definition = definitions().iter().find(|entry| entry.id == "cli.help.option.history")
        .expect("existing history help definition");
    assert_eq!(definition.parameters.len(), 1);
    assert_eq!(definition.parameters[0].name, "option");
    assert_eq!(definition.parameters[0].kind, ParameterKind::Code);
    assert_eq!(definition.one, None);
    assert_eq!(definition.plural, None);
    assert_eq!(
        definition.other,
        "  {option}\n      Nonzero retained history is unsupported; use 0 or omit this option."
    );
    assert_eq!(
        Localizer::english().render(
            &Message::new("cli.help.option.history").arg("option", Value::Code("--history SIZE".into()))
        ),
        Ok("  --history SIZE\n      Nonzero retained history is unsupported; use 0 or omit this option.".into())
    );
    let output = run_cix(&["--help"]);
    assert_eq!(output.status.code(), Some(0));
    assert!(output.stderr.is_empty(), "help stderr: {:?}", output.stderr);
    let text = String::from_utf8(output.stdout).expect("help UTF-8");
    let selected = "  --history SIZE              Nonzero retained history is unsupported; use 0 or omit this option.";
    assert_eq!(text.lines().filter(|line| *line == selected).count(), 1);
    assert_eq!(text.lines().filter(|line| line.contains("--history SIZE")).count(), 1);
}

#[test]
fn nonzero_history_is_rejected_before_stdin_work_with_existing_exit_and_error() {
    let output = run_cix(&["--history", "1B", "--memory", "64MiB", "--threads", "1", "-c", "-"]);
    assert_eq!(output.status.code(), Some(2));
    assert!(output.stdout.is_empty(), "rejected history wrote stdout");
    assert_eq!(
        output.stderr,
        b"cix: persistent history is not supported by the current native routes\n"
    );
}
