# server

Central Dashboard API / orchestration gateway.

Aggregates status from every AegisZero stage (scan → detect → fix → publish → resolve → deploy → pre/post checks → notify) and serves it to the `ui`. Coordinates the pipeline and exposes the state that drives the perimeter **RED → GREEN** transition.
