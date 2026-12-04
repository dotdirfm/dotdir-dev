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
        body.push_str(&format!(r#"<div class="plate"><span>{kind}</span><span>Version {}</span></div>
        <article class="{class}">{preview}<div><h2>{heading}</h2><p>{copy}</p><code>{}</code>
        <div class="actions"><a class="download" href="{}" download>Download VSIX ↓</a><a href="{}">SHA-256</a></div></div></article>"#,s(&v["version"]),escape(&id(&v)),s(&v["files"]["download"]),s(&v["files"]["sha256"])));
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
    assert!(page.contains("/demo.vsix"));
}
#[tokio::main(flavor = "current_thread")]
async fn main() {
    let app = Router::new()
        .route(
            "/",
            get(|| async { entries(false).map(|items| html(items, false)) }),
        )
        .route(
            "/extension/{ns}/{name}",
            get(|Path((ns, name)): Path<(String, String)>| async move {
                lookup(&ns, &name, "latest").map(|v| html(vec![v], true))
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
