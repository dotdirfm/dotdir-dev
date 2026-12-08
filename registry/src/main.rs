use axum::{
    Json, Router,
    extract::{Path, Query},
    http::StatusCode,
    response::Html,
    routing::get,
};
use serde_json::{Value, json};
use std::collections::HashMap;
mod downloads;
mod recommendations;
const DB: &str = "/var/lib/dotdir/registry.sqlite";
type Error = StatusCode;
fn reader() -> Result<rusqlite::Connection, Error> {
    rusqlite::Connection::open_with_flags(DB, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
        .map_err(|_| Error::SERVICE_UNAVAILABLE)
}

fn capabilities(items: Vec<Value>) -> Value {
    let adapters: Vec<_> = items
        .into_iter()
        .filter(|v| {
            v["extensionAdapters"]
                .as_array()
                .is_some_and(|a| !a.is_empty())
        })
        .map(|v| {
            json!({"id":id(&v),"version":v["version"],"targetPlatform":platform(&v),
            "extensionAdapters":v["extensionAdapters"]})
        })
        .collect();
    json!({"version":1,"packages":["dotdirext","vsix"],"checksums":["sha256"],"adapters":adapters})
}

async fn registry_capabilities() -> Result<Json<Value>, Error> {
    Ok(Json(capabilities(entries()?)))
}

#[test]
fn advertise_only_available_adapters() {
    let theme = json!({"name":"midnight","namespace":"dotdirfm"});
    assert_eq!(capabilities(vec![theme.clone()])["adapters"], json!([]));
    let adapter = json!({"name":"vscode-adapter","namespace":"dotdirfm","version":"1.0.0",
        "extensionAdapters":[{"format":"vsix","runtime":"node","protocols":[1]}]});
    let result = capabilities(vec![theme, adapter]);
    assert_eq!(result["adapters"].as_array().unwrap().len(), 1);
    assert_eq!(result["adapters"][0]["id"], "dotdirfm.vscode-adapter");
    assert_eq!(result["adapters"][0]["targetPlatform"], "universal");
    assert_eq!(
        result["adapters"][0]["extensionAdapters"][0]["protocols"],
        json!([1])
    );
}

async fn totals() -> Result<Json<std::collections::BTreeMap<String, u64>>, Error> {
    let db = reader()?;
    let mut stmt = db
        .prepare(
            "SELECT DISTINCT name, coalesce(total, 0)
        FROM packages LEFT JOIN downloads USING(name)",
        )
        .map_err(|_| Error::SERVICE_UNAVAILABLE)?;
    let rows = stmt
        .query_map([], |r| {
            Ok((format!("dotdirfm.{}", r.get::<_, String>(0)?), r.get(1)?))
        })
        .map_err(|_| Error::SERVICE_UNAVAILABLE)?;
    rows.collect::<rusqlite::Result<_>>()
        .map(Json)
        .map_err(|_| Error::SERVICE_UNAVAILABLE)
}

fn entries() -> Result<Vec<Value>, Error> {
    let db = reader()?;
    let mut stmt = db
        .prepare(
            "SELECT metadata, coalesce(total, 0)
                  FROM packages LEFT JOIN downloads USING(name)
                  ORDER BY name, major DESC, minor DESC, patch DESC",
        )
        .map_err(|_| Error::SERVICE_UNAVAILABLE)?;
    let mut result: Vec<Value> = vec![];
    let rows = stmt
        .query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, u64>(1)?)))
        .map_err(|_| Error::SERVICE_UNAVAILABLE)?;
    for row in rows {
        let (raw, count) = row.map_err(|_| Error::SERVICE_UNAVAILABLE)?;
        let mut v: Value = serde_json::from_str(&raw).map_err(|_| Error::SERVICE_UNAVAILABLE)?;
        v["downloadCount"] = json!(count);
        result.push(v)
    }
    Ok(result)
}
fn platform(v: &Value) -> &str {
    v["targetPlatform"].as_str().unwrap_or("universal")
}

// Input is newest first. Pick a compatible version before breaking ties by platform.
fn select(items: Vec<Value>, target: Option<&str>, all: bool) -> Vec<Value> {
    use std::collections::BTreeMap;
    let mut groups = BTreeMap::<String, Vec<Value>>::new();
    for v in items {
        if target.is_some_and(|t| platform(&v) != t && platform(&v) != "universal") {
            continue;
        }
        groups.entry(id(&v)).or_default().push(v);
    }
    groups.into_values().flat_map(|mut releases|{
        releases.sort_by_key(|v|platform(v)!=target.unwrap_or("universal"));
        releases.sort_by_cached_key(|v|std::cmp::Reverse(v["version"].as_str().unwrap_or("").split('.').filter_map(|s|s.parse::<u64>().ok()).collect::<Vec<_>>()));
        if all{return releases}
        let mut seen=std::collections::HashSet::new();
        let downloads=releases.iter().filter(|v|seen.insert(platform(v).to_owned())).map(|v|json!({"targetPlatform":platform(v),"version":v["version"],"files":v["files"]})).collect();
        let mut first=releases.remove(0);
        first["platformDownloads"]=Value::Array(downloads);
        vec![first]
    }).collect()
}
fn id(v: &Value) -> String {
    format!("dotdirfm.{}", v["name"].as_str().unwrap_or_default())
}
fn page(mut items: Vec<Value>, q: &HashMap<String, String>) -> Value {
    let query = q.get("query").cloned().unwrap_or_default().to_lowercase();
    items.retain(|v| {
        q.get("extensionId")
            .is_none_or(|s| s.eq_ignore_ascii_case(&id(v)))
            && format!("{} {} {}", id(v), v["displayName"], v["description"])
                .to_lowercase()
                .contains(&query)
    });
    let n = |key: &str, default: usize| q.get(key).and_then(|s| s.parse().ok()).unwrap_or(default);
    if q.get("sortBy").is_some_and(|s| s == "downloadCount") {
        items.sort_by_key(|v| std::cmp::Reverse(v["downloadCount"].as_u64().unwrap_or(0)));
    }
    if q.get("includeDownloadCounts").is_some_and(|s| s == "false") {
        for v in &mut items {
            if let Some(obj) = v.as_object_mut() {
                obj.remove("downloadCount");
            }
        }
    }
    let offset = n("offset", 0);
    json!({"totalSize":items.len(),"offset":offset,"extensions":items.into_iter().skip(offset).take(n("size",20).min(100)).collect::<Vec<_>>()})
}
async fn search(Query(q): Query<HashMap<String, String>>) -> Result<Json<Value>, Error> {
    Ok(Json(page(
        select(
            entries()?,
            q.get("targetPlatform").map(String::as_str),
            q.get("includeAllVersions").is_some_and(|s| s == "true"),
        ),
        &q,
    )))
}
fn lookup(ns: &str, name: &str, version: &str, target: Option<&str>) -> Result<Value, Error> {
    let items = entries()?
        .into_iter()
        .filter(|v| {
            id(v).eq_ignore_ascii_case(&format!("{ns}.{name}"))
                && (version == "latest" || v["version"] == version)
                && target.is_none_or(|t| platform(v) == t)
        })
        .collect();
    select(items, target, false)
        .into_iter()
        .next()
        .ok_or(Error::NOT_FOUND)
}
async fn detail(
    Path((ns, name, version)): Path<(String, String, String)>,
) -> Result<Json<Value>, Error> {
    lookup(&ns, &name, &version, None).map(Json)
}
async fn targeted(
    Path((ns, name, target, version)): Path<(String, String, String, String)>,
) -> Result<Json<Value>, Error> {
    lookup(&ns, &name, &version, Some(&target)).map(Json)
}
fn escape(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
}
fn download_url(value: &Value) -> String {
    let url = value.as_str().unwrap_or_default();
    match url.strip_suffix(".vsix") {
        Some(legacy) => escape(&format!("{legacy}.dotdirext")),
        None => escape(url),
    }
}
fn html(items: Vec<Value>, detail: bool) -> Html<String> {
    let mut title = "Extensions".to_string();
    let mut description =
        "Themes and tools published by DotDir. Browse the wider Open VSX catalog from the app."
            .to_string();
    let mut canonical = "https://extensions.dotdir.dev/".to_string();
    let mut body = String::new();
    for v in items {
        let s = |x: &Value| escape(x.as_str().unwrap_or_default());
        let name = s(&v["displayName"]);
        let path = format!("/extension/dotdirfm/{}", s(&v["name"]));
        let summary = s(&v["description"]);
        let midnight = id(&v) == "dotdirfm.midnight";
        if detail {
            title = name.clone();
            description = summary.clone();
            canonical = format!("https://extensions.dotdir.dev{path}");
        }
        let kind = if midnight { "Color theme" } else { "Extension" };
        let preview = if midnight {
            r#"<a href="https://dotdir.dev/dotdir.png"><img width="2400" height="1602" style="height:auto" src="https://dotdir.dev/dotdir.png" alt="Open full-size preview of DotDir Midnight with Material file icons"></a>"#
        } else {
            ""
        };
        let heading = if detail && midnight {
            "Using Midnight".to_string()
        } else if detail {
            "Package".to_string()
        } else {
            format!(r#"<a href="{path}">{name} ↗</a>"#)
        };
        let copy = if detail && midnight {
            r#"After installing, open <strong>Installed</strong>, select DotDir Midnight and choose <strong>Use Color Theme</strong>. The screenshot also uses <a href="https://github.com/material-extensions/vscode-material-icon-theme">Material Icon Theme</a>, available separately."#
        } else if detail {
            ""
        } else {
            &summary
        };
        let class = if midnight { "preview" } else { "plain" };
        let variants = v["platformDownloads"]
            .as_array()
            .map(Vec::as_slice)
            .unwrap_or(std::slice::from_ref(&v));
        let downloads=variants.iter().map(|item|format!(r#"<div class="actions"><a class="download" href="{}" download>Download .dotdirext · {} · {} ↓</a><a href="{}">SHA-256</a></div>"#,download_url(&item["files"]["download"]),escape(platform(item)),s(&item["version"]),s(&item["files"]["sha256"]))).collect::<String>();
        let count = v["downloadCount"].as_u64().unwrap_or(0);
        let unit = if count == 1 { "download" } else { "downloads" };
        body.push_str(&format!(r#"<div class="plate"><span>{kind}</span><span>Version {} · {count} {unit}</span></div>
        <article class="{class}">{preview}<div><h2>{heading}</h2><p>{copy}</p><code>{}</code>{downloads}</div></article>"#,s(&v["version"]),escape(&id(&v))));
    }
    Html(
        include_str!("catalog.html")
            .replace("{{canonical}}", &canonical)
            .replace("{{title}}", &title)
            .replace("{{description}}", &description)
            .replace("{{intro}}", &description)
            .replace("{{items}}", &body),
    )
}

#[test]
fn catalog_escapes_metadata_and_links_to_the_package() {
    let item = json!({"name":"demo","displayName":"A & B","description":"<script>alert(1)</script>","version":"1.0.0","files":{"download":"/demo.vsix","sha256":"/sha"}});
    let index = html(vec![item.clone()], false).0;
    assert!(index.contains("/extension/dotdirfm/demo"));
    assert!(!index.contains("<script>"));
    let page = html(vec![item], true).0;
    assert!(page.contains("<h1>A &amp; B</h1>"));
    assert!(page.contains("/demo.dotdirext"));
}
#[tokio::main(flavor = "current_thread")]
async fn main() {
    downloads::init(&rusqlite::Connection::open(DB).expect("open registry"))
        .expect("initialize counts");
    let app = Router::new()
        .route("/api/files/{*path}", get(downloads::package))
        .route("/api/-/capabilities", get(registry_capabilities))
        .route("/api/-/recommendations", get(recommendations::index))
        .route("/api/-/downloads", get(totals))
        .route(
            "/",
            get(|| async { entries().map(|items| html(select(items, None, false), false)) }),
        )
        .route(
            "/extension/{ns}/{name}",
            get(|Path((ns, name)): Path<(String, String)>| async move {
                lookup(&ns, &name, "latest", None).map(|v| html(vec![v], true))
            }),
        )
        .route("/api/-/search", get(search))
        .route("/api/-/query", get(search))
        .route("/api/{ns}/{name}/{version}", get(detail))
        .route("/api/{ns}/{name}/{target}/{version}", get(targeted));
    axum::serve(
        tokio::net::TcpListener::bind("127.0.0.1:8317")
            .await
            .unwrap(),
        app,
    )
    .await
    .unwrap()
}
#[test]
fn search_and_page() {
    let items = vec![json!({"name":"one"}), json!({"name":"two"})];
    let p = page(
        items,
        &HashMap::from([
            ("query".into(), "DOTDIRFM".into()),
            ("offset".into(), "1".into()),
        ]),
    );
    assert_eq!(p["totalSize"], 2);
    assert_eq!(p["extensions"][0]["name"], "two");
}

#[test]
fn compatible_versions_and_downloads() {
    let entries = || {
        [
            ("win32-x64", "1.11.0"),
            ("universal", "1.10.0"),
            ("linux-x64", "1.10.0"),
            ("darwin-arm64", "1.9.0"),
        ]
        .into_iter()
        .map(|(t, v)| json!({"name":"sample","version":v,"targetPlatform":t}))
        .collect()
    };
    let linux = select(entries(), Some("linux-x64"), false);
    assert_eq!(linux.len(), 1);
    assert_eq!(platform(&linux[0]), "linux-x64");
    assert_eq!(
        platform(&select(entries(), Some("darwin-arm64"), false)[0]),
        "universal"
    );
    assert_eq!(
        select(entries(), None, false)[0]["platformDownloads"]
            .as_array()
            .unwrap()
            .len(),
        4
    );
    assert_eq!(select(entries(), Some("linux-x64"), true).len(), 2);
}

#[test]
fn counts_sort_before_pagination_and_can_be_omitted_for_static_builds() {
    let items = vec![
        json!({"name":"one","downloadCount":0}),
        json!({"name":"two","downloadCount":4}),
    ];
    let result = page(
        items.clone(),
        &HashMap::from([
            ("sortBy".into(), "downloadCount".into()),
            ("size".into(), "1".into()),
        ]),
    );
    assert_eq!(result["extensions"][0]["name"], "two");
    assert_eq!(result["extensions"][0]["downloadCount"], 4);
    let stable = page(
        items,
        &HashMap::from([("includeDownloadCounts".into(), "false".into())]),
    );
    assert!(stable["extensions"][0].get("downloadCount").is_none());
}
