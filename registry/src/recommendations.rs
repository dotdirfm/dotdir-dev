//! Public, path-independent matching metadata. Read installed manifests so
//! packages imported before this endpoint existed participate without migration.
use super::*;
use std::path::Path as FilePath;

fn list(v: &Value) -> Vec<&str> {
    v.as_array()
        .into_iter()
        .flatten()
        .filter_map(Value::as_str)
        .collect()
}
fn rules(m: &Value) -> Vec<Value> {
    let c = &m["contributes"];
    let mut out = vec![];
    let mut add = |kind: &str,
                   lang: &str,
                   extensions: Vec<&str>,
                   names: Vec<&str>,
                   mime: Vec<&str>| {
        if !lang.is_empty() || !extensions.is_empty() || !names.is_empty() || !mime.is_empty() {
            out.push(json!({"kind":kind,"language":lang,"extensions":extensions,"filenames":names,"mimetypes":mime}));
        }
    };
    let v = &c["dotdirViewer"];
    add(
        "viewer",
        "",
        list(&v["extensions"]),
        vec![],
        list(&v["mimetypes"]),
    );
    let a = &c["archiveFormat"];
    add(
        "archive",
        "",
        list(&a["suffixes"]),
        vec![],
        list(&a["mimetypes"]),
    );
    for v in c["dotdirVirtualDocuments"].as_array().into_iter().flatten() {
        if let Some(ext) = v["extension"].as_str() {
            add("language", ext, vec![ext], vec![], vec![])
        }
    }
    for key in ["treeSitterGrammars", "grammars"] {
        for g in c[key].as_array().into_iter().flatten() {
            let Some(id) = g["language"].as_str() else {
                continue;
            };
            let l = c["languages"]
                .as_array()
                .into_iter()
                .flatten()
                .find(|l| l["id"] == id)
                .unwrap_or(&Value::Null);
            let mut ext = list(&l["extensions"]);
            ext.extend(list(&g["fileTypes"]));
            add(
                "highlight",
                id,
                ext,
                list(&l["filenames"]),
                list(&l["mimetypes"]),
            );
        }
    }
    for r in c["fileRecommendations"].as_array().into_iter().flatten() {
        if let Some(kind @ ("archive" | "viewer" | "language" | "formatter" | "highlight")) =
            r["kind"].as_str()
        {
            add(
                kind,
                r["language"].as_str().unwrap_or_default(),
                list(&r["extensions"]),
                list(&r["filenames"]),
                list(&r["mimetypes"]),
            );
        }
    }
    out
}

fn item(root: &FilePath, v: Value) -> Option<Value> {
    let name = v["name"].as_str()?;
    let version = v["version"].as_str()?;
    let target = platform(&v);
    if ![name, version, target].iter().all(|s| {
        !s.is_empty()
            && !s.starts_with('.')
            && s.bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
    }) {
        return None;
    }
    let mut path = root.join(name);
    if target != "universal" {
        path.push(target)
    }
    let file = path.join(version).join("package.json");
    if file.metadata().ok()?.len() > 2 * 1024 * 1024 {
        return None;
    }
    let m = serde_json::from_slice(&std::fs::read(file).ok()?).ok()?;
    let rules = rules(&m);
    (!rules.is_empty()).then(||json!({"namespace":v["namespace"],"name":name,"displayName":v["displayName"],"version":version,"targetPlatform":target,"rules":rules}))
}

pub(super) async fn index(Query(q): Query<HashMap<String, String>>) -> Result<Json<Value>, Error> {
    tokio::task::spawn_blocking(move || {
        let items = select(
            entries()?,
            q.get("targetPlatform").map(String::as_str),
            false,
        );
        let packages: Vec<_> = items
            .into_iter()
            .filter_map(|v| item(FilePath::new("/srv/dotdir/packages"), v))
            .collect();
        Ok(Json(json!({"version":1,"packages":packages})))
    })
    .await
    .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?
}

#[test]
fn emits_only_matching_metadata() {
    let result = rules(
        &json!({"contributes":{"archiveFormat":{"suffixes":["tar.zst"]},"languages":[{"id":"abc","filenames":["Example"],"extensions":[".abc"]}],"grammars":[{"language":"abc","path":"private"}],"dotdirVirtualDocuments":[{"extension":"abc"}],"fileRecommendations":[{"kind":"formatter","mimetypes":["text/example"]}]}}),
    );
    assert_eq!(result.len(), 4);
    assert_eq!(result[0]["extensions"][0], "tar.zst");
    assert_eq!(result[2]["filenames"][0], "Example");
    assert_eq!(result[3]["mimetypes"][0], "text/example");
    assert!(!format!("{result:?}").contains("private"));
}
