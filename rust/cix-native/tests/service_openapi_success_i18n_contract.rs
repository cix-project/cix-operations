#![cfg(feature = "server")]
// SPDX-License-Identifier: MIT
// SOURCE only: no service listener, engine, credentials or remote operation.
// The complete-document test needs separately captured, source-bound prechange
// fixtures. Their absence is a missing validation input, never a skipped PASS.
use cix_native::i18n::{
    definitions, Catalog, Direction, Localizer, Message, Number, PluralCategory,
    RenderError, Value,
};
use cix_native::service::schemas::openapi;
use serde_json::Value as Json;
use sha2::{Digest, Sha256};
use std::{fs, path::PathBuf};

const ID: &str = "service.openapi.response.successful_operation";
const ENGLISH: &str = "Successful operation";
const PRECHANGE_COMMIT: &str = "9e2cf8bb6e9b91da0deced49032bfcf72e920685";
const PRECHANGE_SCHEMAS_BLOB: &str = "de29bfdd250d4faed0cb3c5ce043b76f3e4c91c1";

struct SyntheticCatalog(Option<&'static str>);
impl Catalog for SyntheticCatalog {
    fn locale(&self) -> &str { "synthetic-test" }
    fn direction(&self) -> Direction { Direction::Ltr }
    fn pattern(&self, id: &str, _: PluralCategory) -> Option<&str> {
        if id == ID { self.0 } else { None }
    }
    fn plural_category(&self, _: &Number) -> PluralCategory { PluralCategory::Other }
    fn format_number(&self, number: &Number) -> String { number.to_string() }
}

#[test]
fn successful_operation_is_an_exact_zero_argument_definition() {
    let matches = definitions().iter().filter(|entry| entry.id == ID).collect::<Vec<_>>();
    assert_eq!(matches.len(), 1, "compose the actual generated definition first");
    let definition = matches[0];
    assert!(definition.parameters.is_empty());
    assert_eq!(definition.other, ENGLISH);
    assert!(definition.one.is_none());
    assert!(definition.plural.is_none());
    assert!(!definition.context.is_empty());
    assert_eq!(Localizer::english().render(&Message::new(ID)), Ok(ENGLISH.to_owned()));
    let extra = Message::new(ID).arg("count", Value::Number(Number::Unsigned(1)));
    assert_eq!(Localizer::english().render(&extra), Err(RenderError::InvalidArguments));
}

#[test]
fn missing_or_invalid_translated_patterns_fall_back_wholly_to_english() {
    for pattern in [None, Some("{invented}"), Some("Unclosed {"), Some("Unclosed }")] {
        let catalog = SyntheticCatalog(pattern);
        assert_eq!(Localizer::new(&catalog).render(&Message::new(ID)), Ok(ENGLISH.to_owned()));
    }
    let catalog = SyntheticCatalog(Some("Succès 🧭"));
    assert_eq!(Localizer::new(&catalog).render(&Message::new(ID)), Ok("Succès 🧭".to_owned()));
}

#[test]
fn both_complete_default_documents_match_qualified_prechange_bytes() {
    let root = PathBuf::from(std::env::var_os("CIX_OPENAPI_PRECHANGE_FIXTURES")
        .expect("supply the separately qualified prechange fixture root"));
    let manifest: Json = serde_json::from_slice(&fs::read(root.join("manifest.json"))
        .expect("read the source-bound fixture manifest")).expect("parse fixture manifest");
    assert_eq!(manifest["source_commit"], PRECHANGE_COMMIT);
    assert_eq!(manifest["schemas_blob"], PRECHANGE_SCHEMAS_BLOB);
    for (compatibility, name) in [(false, "compatibility-false.json"),
                                  (true, "compatibility-true.json")] {
        let entry = &manifest["files"][name];
        assert_eq!(entry["filename"], name);
        let expected = fs::read(root.join(name)).expect("read captured prechange bytes");
        assert_eq!(entry["bytes"].as_u64(), Some(expected.len() as u64));
        let digest = format!("{:x}", Sha256::digest(&expected));
        assert_eq!(entry["sha256"].as_str(), Some(digest.as_str()));
        let expected_value: Json = serde_json::from_slice(&expected).expect("parse prechange document");
        let actual = openapi(compatibility);
        assert_eq!(actual, expected_value);
        assert_eq!(serde_json::to_vec(&actual).expect("serialize actual document"), expected);
    }
}
