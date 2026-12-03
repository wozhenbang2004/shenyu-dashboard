use axum::routing::get;
use shenyu_client_rust::axum_impl::ShenYuRouter;
use shenyu_client_rust::config::ShenYuConfig;
use shenyu_client_rust::core::ShenyuClient;
use shenyu_client_rust::IRouter;

async fn health() -> &'static str {
    "ok"
}

fn main() {
    let case = std::env::var("SHENYU_IT_CASE").unwrap();
    let app = match case.as_str() {
        "09" => ShenYuRouter::<()>::new("r4-rust")
            .nest(
                "/api",
                ShenYuRouter::new("api").route("/health", "health", get(health)),
            )
            .nest("", ShenYuRouter::new("root").route("/", "root", get(health))),
        "10" => ShenYuRouter::<()>::new("r4-rust").route("/health", "health", get(health)),
        _ => panic!("invalid test case"),
    };
    let config_file = std::env::var("SHENYU_IT_CONFIG").unwrap();
    let config = ShenYuConfig::from_yaml_file(&config_file).unwrap();
    let client = ShenyuClient::new(config, app.app_name(), app.uri_infos(), 18_249).unwrap();
    client.register().expect("register through the public SDK");
}
