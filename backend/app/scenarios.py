"""Predefined simulated demonstration scenarios (>= 15 interconnected services each)."""

from .schemas import DependencyEdge, Position, ServiceNode


def _edge(
    source: str,
    target: str,
    dep_type: str = "mandatory",
    weight: float = 1.0,
    threshold: float | None = None,
    label: str = "",
) -> DependencyEdge:
    return DependencyEdge(
        id=f"e_{source}__{target}",
        source=source,
        target=target,
        dependency_type=dep_type,  # type: ignore[arg-type]
        weight=weight,
        threshold=threshold,
        label=label or dep_type,
    )


def get_predefined_scenarios() -> list[dict]:
    """Return 3 realistic simulated infrastructure topologies (16 services each)."""

    # ------------------------------------------------------------------
    # SCENARIO 1: E-Commerce Infrastructure (16 services)
    # ------------------------------------------------------------------
    ecom_nodes = [
        ServiceNode(
            id="user_db", name="User Database", category="Data Store",
            criticality=0.95, recovery_cost=30.0, recovery_time=4.0,
            position=Position(x=80, y=100),
            description="Primary relational store for accounts, credentials, and profiles (Simulated).",
        ),
        ServiceNode(
            id="storage", name="Storage", category="Infrastructure",
            criticality=0.88, recovery_cost=26.0, recovery_time=3.5,
            position=Position(x=80, y=260),
            description="Distributed object and block storage cluster (Simulated).",
        ),
        ServiceNode(
            id="cache", name="Cache", category="Data Store",
            criticality=0.72, recovery_cost=12.0, recovery_time=1.5,
            position=Position(x=80, y=420),
            description="In-memory Redis cache for hot catalog and session lookups (Simulated).",
        ),
        ServiceNode(
            id="message_queue", name="Message Queue", category="Messaging",
            criticality=0.82, recovery_cost=18.0, recovery_time=2.5,
            position=Position(x=80, y=580),
            description="Event broker decoupling asynchronous order, payment, and alert flows (Simulated).",
        ),
        ServiceNode(
            id="auth", name="Authentication", category="Security",
            criticality=0.94, recovery_cost=22.0, recovery_time=2.5,
            position=Position(x=340, y=100),
            description="Identity verification and JWT token issuance service (Simulated).",
        ),
        ServiceNode(
            id="inventory", name="Inventory Service", category="Core Domain",
            criticality=0.80, recovery_cost=18.0, recovery_time=2.5,
            position=Position(x=340, y=260),
            description="Tracks SKU stock reservations and warehouse counts (Simulated).",
        ),
        ServiceNode(
            id="search", name="Search Service", category="Discovery",
            criticality=0.68, recovery_cost=14.0, recovery_time=2.0,
            position=Position(x=340, y=420),
            description="Full-text catalog indexing and query engine (Simulated).",
        ),
        ServiceNode(
            id="external_int", name="External Integration", category="Gateway",
            criticality=0.74, recovery_cost=20.0, recovery_time=3.0,
            position=Position(x=340, y=580),
            description="Third-party payment rail, tax, and shipping carrier connector (Simulated).",
        ),
        ServiceNode(
            id="payment", name="Payment Service", category="Core Domain",
            criticality=0.96, recovery_cost=28.0, recovery_time=3.5,
            failure_threshold=0.5, degrade_threshold=0.25,
            position=Position(x=620, y=160),
            description="Processes checkout authorization, capture, and ledger settlement (Simulated).",
        ),
        ServiceNode(
            id="order_mgmt", name="Order Management", category="Core Domain",
            criticality=0.92, recovery_cost=24.0, recovery_time=3.0,
            failure_threshold=0.5, degrade_threshold=0.25,
            position=Position(x=620, y=340),
            description="Orchestrates cart checkout, order state machine, and fulfillment (Simulated).",
        ),
        ServiceNode(
            id="recommendation", name="Recommendation Engine", category="Intelligence",
            criticality=0.45, recovery_cost=10.0, recovery_time=1.5,
            position=Position(x=620, y=520),
            description="Personalized product ranking and cross-sell inference (Simulated).",
        ),
        ServiceNode(
            id="notification", name="Notification Service", category="Messaging",
            criticality=0.62, recovery_cost=11.0, recovery_time=1.5,
            position=Position(x=890, y=120),
            description="Dispatches order confirmations, OTPs, and shipment alerts (Simulated).",
        ),
        ServiceNode(
            id="api_gateway", name="API Gateway", category="Edge",
            criticality=0.97, recovery_cost=20.0, recovery_time=2.0,
            failure_threshold=0.7, degrade_threshold=0.25,
            position=Position(x=890, y=290),
            description="Public ingress routing, rate limiting, and request aggregation (Simulated).",
        ),
        ServiceNode(
            id="analytics", name="Analytics", category="Observability",
            criticality=0.42, recovery_cost=9.0, recovery_time=1.5,
            position=Position(x=890, y=460),
            description="Clickstream and conversion telemetry pipeline (Simulated).",
        ),
        ServiceNode(
            id="monitoring", name="Monitoring", category="Observability",
            criticality=0.78, recovery_cost=14.0, recovery_time=2.0,
            position=Position(x=890, y=610),
            description="System health metrics, alerting, and distributed tracing collector (Simulated).",
        ),
        ServiceNode(
            id="cdn_lb", name="CDN & Edge LB", category="Edge",
            criticality=0.85, recovery_cost=16.0, recovery_time=1.5,
            position=Position(x=1150, y=290),
            description="Global traffic load balancer and static asset edge delivery (Simulated).",
        ),
    ]

    ecom_edges = [
        _edge("user_db", "auth", "mandatory"),
        _edge("cache", "auth", "optional"),
        _edge("storage", "inventory", "mandatory"),
        _edge("cache", "inventory", "optional"),
        _edge("storage", "search", "mandatory"),
        _edge("cache", "search", "optional"),
        _edge("auth", "payment", "mandatory"),
        _edge("user_db", "payment", "mandatory"),
        _edge("external_int", "payment", "threshold", weight=0.6),
        _edge("message_queue", "payment", "threshold", weight=0.4),
        _edge("payment", "order_mgmt", "mandatory"),
        _edge("inventory", "order_mgmt", "mandatory"),
        _edge("message_queue", "order_mgmt", "optional"),
        _edge("search", "recommendation", "optional"),
        _edge("storage", "recommendation", "threshold", weight=0.6),
        _edge("cache", "recommendation", "threshold", weight=0.4),
        _edge("message_queue", "notification", "mandatory"),
        _edge("order_mgmt", "notification", "optional"),
        _edge("auth", "api_gateway", "mandatory"),
        _edge("order_mgmt", "api_gateway", "threshold", weight=0.5),
        _edge("search", "api_gateway", "threshold", weight=0.3),
        _edge("recommendation", "api_gateway", "optional"),
        _edge("message_queue", "analytics", "optional"),
        _edge("order_mgmt", "analytics", "optional"),
        _edge("storage", "monitoring", "optional"),
        _edge("message_queue", "monitoring", "optional"),
        _edge("api_gateway", "cdn_lb", "mandatory"),
        _edge("storage", "cdn_lb", "optional"),
    ]

    # ------------------------------------------------------------------
    # SCENARIO 2: Cloud Service Infrastructure (16 services)
    # ------------------------------------------------------------------
    cloud_nodes = [
        ServiceNode(id="dns_resolver", name="DNS Resolver", category="Networking", criticality=0.96, recovery_cost=18.0, recovery_time=1.5, position=Position(x=80, y=100), description="Internal & external service discovery DNS plane (Simulated)."),
        ServiceNode(id="secrets_vault", name="Secrets Vault", category="Security", criticality=0.95, recovery_cost=26.0, recovery_time=3.0, position=Position(x=80, y=260), description="KMS keys, TLS certificates, and runtime credential store (Simulated)."),
        ServiceNode(id="block_storage", name="Block Storage", category="Infrastructure", criticality=0.90, recovery_cost=28.0, recovery_time=4.0, position=Position(x=80, y=420), description="Replicated persistent NVMe storage volumes (Simulated)."),
        ServiceNode(id="object_storage", name="Object Storage", category="Infrastructure", criticality=0.86, recovery_cost=24.0, recovery_time=3.5, position=Position(x=80, y=580), description="Multi-AZ blob store for artifacts, snapshots, and logs (Simulated)."),
        ServiceNode(id="identity_provider", name="Identity Provider", category="Security", criticality=0.93, recovery_cost=22.0, recovery_time=2.5, position=Position(x=340, y=140), description="OIDC/IAM policy enforcement and workload identity (Simulated)."),
        ServiceNode(id="container_registry", name="Container Registry", category="Platform", criticality=0.79, recovery_cost=16.0, recovery_time=2.0, position=Position(x=340, y=300), description="Signed OCI image registry for cluster deployments (Simulated)."),
        ServiceNode(id="distributed_cache", name="Distributed Cache", category="Data Store", criticality=0.74, recovery_cost=14.0, recovery_time=1.5, position=Position(x=340, y=460), description="Shared ephemeral state and routing cache (Simulated)."),
        ServiceNode(id="control_plane", name="Control Plane", category="Orchestration", criticality=0.94, recovery_cost=30.0, recovery_time=3.5, failure_threshold=0.5, degrade_threshold=0.25, position=Position(x=620, y=180), description="Cluster API server, etcd state, and reconciliation loop (Simulated)."),
        ServiceNode(id="compute_scheduler", name="Compute Scheduler", category="Orchestration", criticality=0.89, recovery_cost=22.0, recovery_time=2.5, position=Position(x=620, y=340), description="Places pods/VMs onto healthy worker nodes (Simulated)."),
        ServiceNode(id="service_mesh", name="Service Mesh", category="Networking", criticality=0.84, recovery_cost=18.0, recovery_time=2.0, failure_threshold=0.5, degrade_threshold=0.25, position=Position(x=620, y=500), description="mTLS sidecar proxy control and east-west traffic routing (Simulated)."),
        ServiceNode(id="serverless_runtime", name="Serverless Runtime", category="Compute", criticality=0.76, recovery_cost=16.0, recovery_time=2.0, position=Position(x=890, y=140), description="Event-driven microVM function execution pool (Simulated)."),
        ServiceNode(id="api_proxy", name="API Proxy", category="Edge", criticality=0.91, recovery_cost=18.0, recovery_time=2.0, position=Position(x=890, y=300), description="L7 reverse proxy and tenant ingress gateway (Simulated)."),
        ServiceNode(id="telemetry_collector", name="Telemetry Collector", category="Observability", criticality=0.70, recovery_cost=12.0, recovery_time=1.5, position=Position(x=890, y=460), description="OpenTelemetry metrics and trace ingestion pipeline (Simulated)."),
        ServiceNode(id="log_aggregator", name="Log Aggregator", category="Observability", criticality=0.58, recovery_cost=10.0, recovery_time=1.5, position=Position(x=890, y=610), description="Centralized structured log indexing and retention (Simulated)."),
        ServiceNode(id="billing_engine", name="Billing Engine", category="Business", criticality=0.65, recovery_cost=15.0, recovery_time=2.0, position=Position(x=1150, y=420), description="Metered usage aggregation and quota accounting (Simulated)."),
        ServiceNode(id="edge_router", name="Edge Router", category="Edge", criticality=0.97, recovery_cost=20.0, recovery_time=2.0, position=Position(x=1150, y=220), description="BGP edge ingress and DDoS scrubbing frontend (Simulated)."),
    ]

    cloud_edges = [
        _edge("dns_resolver", "identity_provider", "mandatory"),
        _edge("secrets_vault", "identity_provider", "mandatory"),
        _edge("object_storage", "container_registry", "mandatory"),
        _edge("secrets_vault", "container_registry", "optional"),
        _edge("identity_provider", "control_plane", "mandatory"),
        _edge("block_storage", "control_plane", "mandatory"),
        _edge("dns_resolver", "control_plane", "threshold", weight=0.6),
        _edge("distributed_cache", "control_plane", "threshold", weight=0.4),
        _edge("control_plane", "compute_scheduler", "mandatory"),
        _edge("container_registry", "compute_scheduler", "optional"),
        _edge("secrets_vault", "service_mesh", "mandatory"),
        _edge("dns_resolver", "service_mesh", "mandatory"),
        _edge("compute_scheduler", "serverless_runtime", "mandatory"),
        _edge("service_mesh", "serverless_runtime", "optional"),
        _edge("service_mesh", "api_proxy", "mandatory"),
        _edge("identity_provider", "api_proxy", "mandatory"),
        _edge("compute_scheduler", "api_proxy", "threshold", weight=0.5),
        _edge("distributed_cache", "api_proxy", "threshold", weight=0.5),
        _edge("service_mesh", "telemetry_collector", "optional"),
        _edge("object_storage", "log_aggregator", "mandatory"),
        _edge("telemetry_collector", "log_aggregator", "optional"),
        _edge("telemetry_collector", "billing_engine", "mandatory"),
        _edge("block_storage", "billing_engine", "optional"),
        _edge("api_proxy", "edge_router", "mandatory"),
        _edge("dns_resolver", "edge_router", "mandatory"),
    ]

    # ------------------------------------------------------------------
    # SCENARIO 3: Smart Infrastructure Network (16 services)
    # ------------------------------------------------------------------
    smart_nodes = [
        ServiceNode(id="grid_substation", name="Grid Substation", category="Energy", criticality=0.98, recovery_cost=34.0, recovery_time=4.5, position=Position(x=80, y=120), description="Primary high-voltage municipal power substation (Simulated)."),
        ServiceNode(id="backup_generator", name="Backup Generator", category="Energy", criticality=0.82, recovery_cost=18.0, recovery_time=2.0, position=Position(x=80, y=300), description="Diesel/battery microgrid failover reserve (Simulated)."),
        ServiceNode(id="fiber_core", name="Fiber Core", category="Telecom", criticality=0.94, recovery_cost=26.0, recovery_time=3.5, position=Position(x=80, y=480), description="Metropolitan optical backbone switching ring (Simulated)."),
        ServiceNode(id="power_hub", name="Power Distribution Hub", category="Energy", criticality=0.95, recovery_cost=24.0, recovery_time=3.0, failure_threshold=0.65, degrade_threshold=0.3, position=Position(x=340, y=200), description="District power routing fed by substation and backup reserve (Simulated)."),
        ServiceNode(id="cellular_backhaul", name="Cellular Backhaul", category="Telecom", criticality=0.86, recovery_cost=18.0, recovery_time=2.5, position=Position(x=340, y=420), description="5G/LTE telemetry backhaul for field IoT controllers (Simulated)."),
        ServiceNode(id="water_pumping", name="Water Pumping Station", category="Utilities", criticality=0.91, recovery_cost=25.0, recovery_time=3.5, position=Position(x=620, y=100), description="Main municipal pressurized water distribution pumps (Simulated)."),
        ServiceNode(id="scada_master", name="SCADA Master", category="Control", criticality=0.93, recovery_cost=22.0, recovery_time=3.0, position=Position(x=620, y=260), description="Supervisory telemetry and actuator control center (Simulated)."),
        ServiceNode(id="env_sensors", name="Environmental Sensors", category="IoT", criticality=0.55, recovery_cost=9.0, recovery_time=1.5, position=Position(x=620, y=420), description="Air quality, flood-level, and seismic sensor mesh (Simulated)."),
        ServiceNode(id="streetlight_ctrl", name="Streetlight Controller", category="Municipal", criticality=0.48, recovery_cost=8.0, recovery_time=1.0, position=Position(x=620, y=580), description="Adaptive smart street lighting grid (Simulated)."),
        ServiceNode(id="treatment_plant", name="Treatment Plant", category="Utilities", criticality=0.89, recovery_cost=28.0, recovery_time=4.0, position=Position(x=890, y=100), description="Automated water filtration and chemical dosing plant (Simulated)."),
        ServiceNode(id="traffic_signal", name="Traffic Signal Controller", category="Mobility", criticality=0.85, recovery_cost=16.0, recovery_time=2.0, position=Position(x=890, y=260), description="Adaptive urban intersection signal timing system (Simulated)."),
        ServiceNode(id="data_clearinghouse", name="Data Clearinghouse", category="Data", criticality=0.74, recovery_cost=14.0, recovery_time=2.0, position=Position(x=890, y=420), description="Real-time city telemetry broker and state store (Simulated)."),
        ServiceNode(id="cloud_telemetry", name="Cloud Telemetry", category="Data", criticality=0.62, recovery_cost=12.0, recovery_time=1.5, position=Position(x=890, y=580), description="Remote analytics warehouse for city operations (Simulated)."),
        ServiceNode(id="transit_dispatch", name="Transit Dispatch", category="Mobility", criticality=0.80, recovery_cost=15.0, recovery_time=2.0, position=Position(x=1150, y=180), description="Public bus and rail scheduling & corridor priority (Simulated)."),
        ServiceNode(id="emergency_dispatch", name="Emergency Dispatch", category="Public Safety", criticality=0.97, recovery_cost=20.0, recovery_time=2.0, failure_threshold=0.55, degrade_threshold=0.25, position=Position(x=1150, y=340), description="911/EMS routing, incident coordination, and green-wave preemption (Simulated)."),
        ServiceNode(id="citizen_portal", name="Citizen Portal", category="Public Interface", criticality=0.50, recovery_cost=10.0, recovery_time=1.5, position=Position(x=1150, y=500), description="Public outage map, transit arrival, and alert portal (Simulated)."),
    ]

    smart_edges = [
        _edge("grid_substation", "power_hub", "threshold", weight=0.7),
        _edge("backup_generator", "power_hub", "threshold", weight=0.3),
        _edge("fiber_core", "cellular_backhaul", "mandatory"),
        _edge("power_hub", "cellular_backhaul", "mandatory"),
        _edge("power_hub", "water_pumping", "mandatory"),
        _edge("power_hub", "scada_master", "mandatory"),
        _edge("fiber_core", "scada_master", "mandatory"),
        _edge("cellular_backhaul", "env_sensors", "mandatory"),
        _edge("power_hub", "streetlight_ctrl", "mandatory"),
        _edge("cellular_backhaul", "streetlight_ctrl", "optional"),
        _edge("water_pumping", "treatment_plant", "mandatory"),
        _edge("scada_master", "treatment_plant", "mandatory"),
        _edge("scada_master", "traffic_signal", "mandatory"),
        _edge("power_hub", "traffic_signal", "mandatory"),
        _edge("fiber_core", "data_clearinghouse", "mandatory"),
        _edge("env_sensors", "data_clearinghouse", "optional"),
        _edge("data_clearinghouse", "cloud_telemetry", "optional"),
        _edge("traffic_signal", "transit_dispatch", "mandatory"),
        _edge("data_clearinghouse", "transit_dispatch", "optional"),
        _edge("scada_master", "emergency_dispatch", "threshold", weight=0.5),
        _edge("cellular_backhaul", "emergency_dispatch", "threshold", weight=0.5),
        _edge("traffic_signal", "emergency_dispatch", "optional"),
        _edge("data_clearinghouse", "citizen_portal", "mandatory"),
        _edge("cloud_telemetry", "citizen_portal", "optional"),
    ]

    return [
        {
            "id": "scenario-ecommerce",
            "scenario_key": "ecommerce",
            "name": "Scenario 1: E-Commerce Infrastructure (Simulated)",
            "description": (
                "Simulated 16-service e-commerce architecture demonstrating how failures in "
                "databases, identity, or payment services cascade through checkout, gateway, and edge layers."
            ),
            "default_seed_failure": "user_db",
            "nodes": ecom_nodes,
            "edges": ecom_edges,
        },
        {
            "id": "scenario-cloud",
            "scenario_key": "cloud",
            "name": "Scenario 2: Cloud Service Infrastructure (Simulated)",
            "description": (
                "Simulated 16-service cloud platform illustrating cascading faults across DNS, secrets vault, "
                "control plane, service mesh, and tenant API gateways."
            ),
            "default_seed_failure": "secrets_vault",
            "nodes": cloud_nodes,
            "edges": cloud_edges,
        },
        {
            "id": "scenario-smart-infra",
            "scenario_key": "smart_infra",
            "name": "Scenario 3: Smart Infrastructure Network (Simulated)",
            "description": (
                "Simulated 16-component smart city infrastructure coupling power distribution, fiber/cellular telecom, "
                "SCADA, water utilities, traffic control, and emergency dispatch."
            ),
            "default_seed_failure": "grid_substation",
            "nodes": smart_nodes,
            "edges": smart_edges,
        },
    ]
