# OpenTelemetry distributed tracing setup. Entirely optional - if no OTLP
# collector endpoint is configured, this module does nothing, so local dev
# and any environment without an observability stack pays no cost.
from __future__ import (
    annotations,  # kept for consistency with the rest of app/core; no forward-referenced hints actually needed here
)

from fastapi import FastAPI  # the app instance FastAPIInstrumentor attaches to
from opentelemetry import trace  # global tracer provider registry
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
    OTLPSpanExporter,  # ships finished spans to an OTLP collector over gRPC
)
from opentelemetry.instrumentation.fastapi import (
    FastAPIInstrumentor,  # auto-instruments every FastAPI route to create spans
)
from opentelemetry.sdk.resources import (  # attaches a service name to every span this process emits
    SERVICE_NAME,
    Resource,
)
from opentelemetry.sdk.trace import (
    TracerProvider,  # the SDK's concrete tracer provider implementation
)
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,  # batches spans before exporting, instead of one network call per span
)
from opentelemetry.sdk.trace.sampling import (
    TraceIdRatioBased,  # samples a configurable fraction of traces
)

from app.core.config import (
    settings,  # OTEL_EXPORTER_OTLP_ENDPOINT (gates everything below) and OTEL_TRACES_SAMPLE_RATE
)


def configure_tracing(app: FastAPI) -> None:
    """No-op unless OTEL_EXPORTER_OTLP_ENDPOINT is set, so local dev and any
    environment without a collector doesn't pay for or fail on tracing."""
    if (
        not settings.OTEL_EXPORTER_OTLP_ENDPOINT
    ):  # the gate: no endpoint configured means skip tracing setup entirely
        return

    provider = TracerProvider(
        resource=Resource.create(
            {SERVICE_NAME: settings.APP_NAME}
        ),  # tags every span from this process with the app's name, so traces are attributable in the collector
        sampler=TraceIdRatioBased(
            settings.OTEL_TRACES_SAMPLE_RATE
        ),  # e.g. 1.0 = trace everything, 0.1 = trace 10% of requests
    )
    provider.add_span_processor(
        BatchSpanProcessor(
            OTLPSpanExporter(endpoint=settings.OTEL_EXPORTER_OTLP_ENDPOINT)
        )  # exporter points at the configured collector; processor batches spans before sending
    )
    trace.set_tracer_provider(provider)  # registers this provider as the process-wide global tracer
    FastAPIInstrumentor.instrument_app(
        app
    )  # wraps every route so incoming requests automatically create/close spans
