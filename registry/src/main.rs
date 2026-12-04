use axum::{
    Json, Router,
    extract::{Path, Query},
    http::StatusCode,
    response::Html,
    routing::get,
};
use serde_json::{Value, json};
use std::collections::HashMap;
type Error = StatusCode;
fn entries(all: bool) -> Result<Vec<Value>, Error> {
    let db = rusqlite::Connection::open_with_flags(
        "/var/lib/dotdir/registry.sqlite",
        rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY,
    )
    .map_err(|_| Error::SERVICE_UNAVAILABLE)?;
    let mut stmt = db
        .prepare("SELECT metadata FROM packages ORDER BY name,major DESC,minor DESC,patch DESC")
        .map_err(|_| Error::SERVICE_UNAVAILABLE)?;
    let mut result: Vec<Value> = vec![];
    let rows = stmt
        .query_map([], |r| r.get::<_, String>(0))
        .map_err(|_| Error::SERVICE_UNAVAILABLE)?;
    for row in rows {
        let v: Value = serde_json::from_str(&row.map_err(|_| Error::SERVICE_UNAVAILABLE)?)
            .map_err(|_| Error::SERVICE_UNAVAILABLE)?;
        if all || result.last().is_none_or(|prev| prev["name"] != v["name"]) {
            result.push(v)
        }
    }
    Ok(result)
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
    let offset = n("offset", 0);
    json!({"totalSize":items.len(),"offset":offset,"extensions":items.into_iter().skip(offset).take(n("size",20).min(100)).collect::<Vec<_>>()})
}
async fn search(Query(q): Query<HashMap<String, String>>) -> Result<Json<Value>, Error> {
    Ok(Json(page(
        entries(q.get("includeAllVersions").is_some_and(|s| s == "true"))?,
        &q,
    )))
}
fn lookup(ns: &str, name: &str, version: &str) -> Result<Value, Error> {
    entries(true)?
        .into_iter()
        .find(|v| {
            id(v).eq_ignore_ascii_case(&format!("{ns}.{name}"))
                && (version == "latest" || v["version"] == version)
        })
        .ok_or(Error::NOT_FOUND)
}
async fn detail(
    Path((ns, name, version)): Path<(String, String, String)>,
) -> Result<Json<Value>, Error> {
    lookup(&ns, &name, &version).map(Json)
}
fn escape(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
}
fn html(items: Vec<Value>) -> Html<String> {
    let mut body = String::from(
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>.dir extensions</title><style>body{max-width:760px;margin:6vh auto;padding:20px;background:#10141c;color:#edf0f5;font:18px/1.6 system-ui}a{color:#ffb454}article{padding:16px 0;border-top:1px solid #39414e}</style><a href='https://dotdir.dev'>.dir</a><h1>Extensions</h1><p>Search by identifier in DotDir or download a VSIX to install manually.</p>",
    );
    for v in items {
        let s = |x: &Value| escape(x.as_str().unwrap_or_default());
        body.push_str(&format!("<article><h2><a href='/extension/dotdirfm/{}'>{}</a></h2><code>{}</code> · {}<p>{}</p><a href='{}'>Download VSIX</a> · <a href='{}'>SHA-256</a></article>",s(&v["name"]),s(&v["displayName"]),escape(&id(&v)),s(&v["version"]),s(&v["description"]),s(&v["files"]["download"]),s(&v["files"]["sha256"])));
    }
    Html(body)
}
#[tokio::main(flavor = "current_thread")]
async fn main() {
    let app = Router::new()
        .route("/", get(|| async { entries(false).map(html) }))
        .route(
            "/extension/{ns}/{name}",
            get(|Path((ns, name)): Path<(String, String)>| async move {
                lookup(&ns, &name, "latest").map(|v| html(vec![v]))
            }),
        )
        .route("/api/-/search", get(search))
        .route("/api/-/query", get(search))
        .route("/api/{ns}/{name}/{version}", get(detail))
        .route("/api/{ns}/{name}/universal/{version}", get(detail));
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
