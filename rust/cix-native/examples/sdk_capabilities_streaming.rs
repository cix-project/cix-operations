//! Portable file-oriented embedding example. See packaging/sdk/RUST.md.
use cix_native::{
    c_api::CIX_STATUS_OK,
    c_capabilities_api::{
        cix_native_buffer_capabilities_query, cix_native_buffer_capabilities_v1,
        CIX_NATIVE_CAPABILITIES_ABI_VERSION_1,
    },
    core::{self, NativeOptions, NativeProfile},
    standard_stream::StreamOptions,
    standard_zstd_stream,
};
use std::{
    env,
    ffi::OsString,
    fs::{File, OpenOptions},
    io::{Read, Write},
    mem::{size_of, MaybeUninit},
    path::Path,
    process::ExitCode,
};

const NATIVE_BUFFER_LIMIT: u64 = 1 << 20;
const HELP: &str = "\
Usage:
  sdk-capabilities-streaming capabilities
  sdk-capabilities-streaming native-encode INPUT OUTPUT INPUT_LIMIT OUTPUT_LIMIT
  sdk-capabilities-streaming native-decode INPUT OUTPUT INPUT_LIMIT OUTPUT_LIMIT
  sdk-capabilities-streaming zstd-encode INPUT OUTPUT INPUT_LIMIT OUTPUT_LIMIT
  sdk-capabilities-streaming zstd-decode INPUT OUTPUT INPUT_LIMIT OUTPUT_LIMIT

Limits are decimal byte counts less than u64::MAX.
Native commands additionally require both limits <= 1048576.
OUTPUT must not exist. On an I/O or streaming error, discard any OUTPUT prefix.
This example uses files, one worker and synchronous calls; no deadline is set.
";

fn capabilities() -> Result<(), String> {
    let mut storage = MaybeUninit::<cix_native_buffer_capabilities_v1>::uninit();
    // SAFETY: storage is writable for exactly this v1 record and is exclusively
    // borrowed for the synchronous call. No record bytes are read on failure.
    let status = unsafe {
        cix_native_buffer_capabilities_query(
            CIX_NATIVE_CAPABILITIES_ABI_VERSION_1,
            storage.as_mut_ptr().cast(),
            size_of::<cix_native_buffer_capabilities_v1>(),
        )
    };
    if status != CIX_STATUS_OK {
        return Err(format!("capability query returned status {status}"));
    }
    // SAFETY: successful v1 query initialized the complete record above.
    let value = unsafe { storage.assume_init() };
    println!(
        "abi_version={} struct_size={} cix_decode_families=0x{:x} \
standard_decode_formats=0x{:x} execution_flags=0x{:x} default_workers={}",
        value.abi_version,
        value.struct_size,
        value.cix_decode_families,
        value.standard_decode_formats,
        value.execution_flags,
        value.default_workers,
    );
    Ok(())
}

fn limit(text: &OsString) -> Result<u64, String> {
    text.to_str()
        .and_then(|s| s.parse::<u64>().ok())
        .filter(|&n| n < u64::MAX)
        .ok_or_else(|| "limits must be decimal byte counts less than u64::MAX".to_string())
}

fn output_file(path: &Path) -> Result<File, String> {
    OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(|e| format!("cannot create new output {}: {e}", path.display()))
}

fn process_file(
    command: &str,
    input_path: &Path,
    output_path: &Path,
    input_limit: u64,
    output_limit: u64,
) -> Result<(), String> {
    let mut input = File::open(input_path)
        .map_err(|e| format!("cannot open input {}: {e}", input_path.display()))?;
    if command.starts_with("native-") {
        let mut bytes = Vec::new();
        // The extra byte distinguishes exact-limit EOF from excess input.
        (&mut input)
            .take(input_limit + 1)
            .read_to_end(&mut bytes)
            .map_err(|e| format!("cannot read native input: {e}"))?;
        if bytes.len() as u64 > input_limit {
            return Err(format!("native input exceeds {input_limit} bytes"));
        }
        let options = NativeOptions {
            profile: NativeProfile::Fast,
            memory_limit: 16 << 20,
            output_limit: output_limit as usize,
            workers: 1,
            ..NativeOptions::default()
        };
        let result = if command == "native-encode" {
            core::encode_buffer(&bytes, &options)
        } else {
            core::decode_buffer(&bytes, &options)
        }
        .map_err(|e| format!("native operation failed: {e}"))?;
        // Native codec failure occurs before creating any output file.
        let mut output = output_file(output_path)?;
        output
            .write_all(&result)
            .and_then(|()| output.flush())
            .map_err(|e| format!("native output I/O failed: {e}; discard output {}", output_path.display()))?;
        println!("native: input={} output={} workers=1", bytes.len(), result.len());
        return Ok(());
    }

    let mut output = output_file(output_path)?;
    let options = StreamOptions {
        level: 1,
        input_limit,
        output_limit,
        cancellation: None,
    };
    let progress = if command == "zstd-encode" {
        standard_zstd_stream::encode_stream(&mut input, &mut output, &options)
    } else {
        standard_zstd_stream::decode_stream(&mut input, &mut output, &options)
    }
    .map_err(|e| format!("Zstd operation failed: {e}; discard output {}", output_path.display()))?;
    println!(
        "zstd: input_read={} input_consumed={} output_produced={} output_written={}",
        progress.input_read,
        progress.input_consumed,
        progress.output_produced,
        progress.output_written,
    );
    Ok(())
}

fn main() -> ExitCode {
    let args: Vec<OsString> = env::args_os().skip(1).collect();
    let command = args.first().and_then(|s| s.to_str()).unwrap_or("");
    if (command == "--help" || command == "-h") && args.len() == 1 {
        print!("{HELP}");
        return ExitCode::SUCCESS;
    }
    if command == "capabilities" && args.len() == 1 {
        return match capabilities() {
            Ok(()) => ExitCode::SUCCESS,
            Err(error) => {
                eprintln!("{error}");
                ExitCode::from(1)
            }
        };
    }
    if !matches!(command, "native-encode" | "native-decode" | "zstd-encode" | "zstd-decode")
        || args.len() != 5
    {
        eprintln!("{HELP}");
        return ExitCode::from(2);
    }
    let limits = limit(&args[3]).and_then(|input| limit(&args[4]).map(|output| (input, output)));
    let (input_limit, output_limit) = match limits {
        Ok(limits) => limits,
        Err(error) => {
            eprintln!("{error}");
            return ExitCode::from(2);
        }
    };
    if command.starts_with("native-")
        && (input_limit > NATIVE_BUFFER_LIMIT || output_limit > NATIVE_BUFFER_LIMIT)
    {
        eprintln!("native buffer limits must both be <= {NATIVE_BUFFER_LIMIT}");
        return ExitCode::from(2);
    }
    match process_file(command, Path::new(&args[1]), Path::new(&args[2]), input_limit, output_limit) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::from(1)
        }
    }
}
