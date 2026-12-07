//! Stream immutable packages. Only aggregate totals go into the registry backup.
use axum::{
    body::Body,
    extract::{Path, Request},
    http::{Method, StatusCode, header},
    response::{IntoResponse, Response},
};
use http_body_util::BodyExt;
use rusqlite::Connection;
use std::path::Path as FsPath;
use tower_http::services::ServeFile;

pub fn init(db: &Connection) -> rusqlite::Result<()> {
    db.execute_batch(
        "CREATE TABLE IF NOT EXISTS downloads(name TEXT PRIMARY KEY, total INTEGER NOT NULL)",
    )
}

fn increment(db: &FsPath, name: &str) -> rusqlite::Result<()> {
    let conn = Connection::open_with_flags(db, rusqlite::OpenFlags::SQLITE_OPEN_READ_WRITE)?;
    conn.execute(
        "INSERT INTO downloads(name, total) VALUES (?1, 1)
         ON CONFLICT(name) DO UPDATE SET total = total + 1",
        [name],
    )?;
    Ok(())
}

pub async fn package(Path(path): Path<String>, req: Request) -> Result<Response, StatusCode> {
    serve(
        FsPath::new("/srv/dotdir/packages"),
        FsPath::new(super::DB),
        &path,
        req,
    )
    .await
}

async fn serve(
    root: &FsPath,
    db: &FsPath,
    path: &str,
    req: Request,
) -> Result<Response, StatusCode> {
    let parts: Vec<_> = path.split('/').collect();
    if !matches!(parts.len(), 3 | 4)
        || !parts.iter().all(|s| {
            !s.is_empty()
                && *s != "."
                && *s != ".."
                && s.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
        })
    {
        return Err(StatusCode::NOT_FOUND);
    }
    let name = parts[0];
    let mut file = root.join(path);
    let other = match file.extension().and_then(|s| s.to_str()) {
        Some("dotdirext") => "vsix",
        Some("vsix") => "dotdirext",
        _ => return Err(StatusCode::NOT_FOUND),
    };
    if file.file_stem().and_then(|s| s.to_str()) != Some(name) {
        return Err(StatusCode::NOT_FOUND);
    }
    if !file.is_file() {
        file.set_extension(other);
    }
    let get = req.method() == Method::GET;
    let mut response = ServeFile::new(file)
        .try_call(req)
        .await
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?
        .into_response();
    if response.status().is_success() && path.ends_with(".dotdirext") {
        response.headers_mut().insert(
            header::CONTENT_TYPE,
            header::HeaderValue::from_static("application/vnd.dotdir.extension"),
        );
        response.headers_mut().insert(
            header::CONTENT_DISPOSITION,
            header::HeaderValue::from_static("attachment"),
        );
    }
    let initial_range = response.status() == StatusCode::PARTIAL_CONTENT
        && response
            .headers()
            .get(header::CONTENT_RANGE)
            .is_some_and(|v| v.as_bytes().starts_with(b"bytes 0-"));
    if !get || !(response.status() == StatusCode::OK || initial_range) {
        return Ok(response);
    }
    let Some(mut remaining) = response
        .headers()
        .get(header::CONTENT_LENGTH)
        .and_then(|v| v.to_str().ok()?.parse::<usize>().ok())
    else {
        return Ok(response);
    };
    let (name, db) = (name.to_owned(), db.to_owned());
    Ok(response.map(move |body| {
        Body::new(body.map_frame(move |frame| {
            if let Some(data) = frame.data_ref()
                && remaining > 0
            {
                remaining = remaining.saturating_sub(data.len());
                if remaining == 0 {
                    let (name, db) = (name.clone(), db.clone());
                    tokio::task::spawn_blocking(move || {
                        if let Err(e) = increment(&db, &name) {
                            eprintln!("download count: {e}");
                        }
                    });
                }
            }
            frame
        }))
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[tokio::test]
    async fn aliases_versions_and_ranges_share_one_total() {
        let root = std::env::temp_dir().join(format!(
            "dotdir-count-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir(&root).unwrap();
        let db = root.join("registry.sqlite");
        let conn = Connection::open(&db).unwrap();
        init(&conn).unwrap();
        for path in [
            "demo/1.0.0/demo.vsix",
            "demo/linux-x64/2.0.0/demo.dotdirext",
        ] {
            let file = root.join(path);
            fs::create_dir_all(file.parent().unwrap()).unwrap();
            fs::write(file, b"package").unwrap();
        }
        for (method, path, range, status, expected) in [
            ("GET", "demo/1.0.0/demo.dotdirext", "", 200, "package"),
            ("GET", "demo/linux-x64/2.0.0/demo.vsix", "", 200, "package"),
            ("GET", "demo/1.0.0/demo.vsix", "bytes=0-2", 206, "pac"),
            ("GET", "demo/1.0.0/demo.vsix", "bytes=3-", 206, "kage"),
            ("HEAD", "demo/1.0.0/demo.vsix", "", 200, ""),
            ("GET", "demo/1.0.0/demo.vsix", "bytes=99-", 416, ""),
            ("GET", "demo/9.0.0/demo.vsix", "", 404, ""),
            ("GET", "demo/../demo.vsix", "", 404, ""),
        ] {
            let mut req = Request::builder().method(method);
            if !range.is_empty() {
                req = req.header(header::RANGE, range);
            }
            let response = serve(&root, &db, path, req.body(Body::empty()).unwrap())
                .await
                .into_response();
            assert_eq!(response.status(), status, "{path}");
            assert_eq!(
                response.into_body().collect().await.unwrap().to_bytes(),
                expected
            );
        }
        // A response dropped before the body is polled must not count.
        drop(
            serve(
                &root,
                &db,
                "demo/1.0.0/demo.vsix",
                Request::new(Body::empty()),
            )
            .await
            .unwrap(),
        );
        let total = || {
            conn.query_row(
                "SELECT coalesce(sum(total),0) FROM downloads WHERE name='demo'",
                [],
                |r| r.get::<_, i64>(0),
            )
            .unwrap()
        };
        for _ in 0..100 {
            if total() >= 3 {
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(10));
        }
        assert_eq!(total(), 3);
        drop(conn);
        fs::remove_dir_all(root).unwrap();
    }
}
