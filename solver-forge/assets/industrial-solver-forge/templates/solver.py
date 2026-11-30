#!/usr/bin/env python3
"""<your-solver-name> -- stdio-json-lines v1 solver skeleton (Python stdlib only).

Protocol (see references/05-solver-protocol.md):

    host -> solver    {"v":"v1","id":1,"op":"init","payload":{...}}
    solver -> host    {"v":"v1","id":1,"ok":true,"payload":{...}}
                      {"v":"v1","id":2,"ok":false,"error":{"code":"...","message":"..."}}

The protocol layer already implements the rules you would otherwise get wrong:

  * five ops only -- init / step / checkpoint / restore / finalize (no sixth op)
  * one line in, one line out; stdout carries protocol frames only
  * stdout logs are forbidden: a single non-JSON line corrupts the whole stream
  * no wall clock, no RNG, no environment, no external file: replay is bit-identical
  * sub-steps: n = ceil(dt / (0.05 * tau_min))          <- the 5% rule
  * conservation residual is reported EVERY frame, accumulated in the same
    discretisation as the state update (not re-quadratured after the fact)
  * every metric is checked finite before it leaves the process

THE PHYSICS IS TWO FUNCTIONS: advance() and metrics(). Everything else is protocol.
Replace the bodies between the "# REPLACE ME" markers; leave the loop alone.

    Placeholder model -- first-order relaxation, deliberately trivial:

        C * dx/dt = q - k * (x - xAmb)                    <- REPLACE ME
        tau_min   = C / k
        substeps  = ceil(dt / (0.05 * tau_min))
        work      = sum((q - k*(x - xAmb)) * h)           # same sub-steps as the state
        residual  = |work - C*(x - x0)| / max(|work|, eps)

Determinism: fixed summation order, IEEE doubles, no data-dependent iteration order.

usage:
    py -3 templates/solver.py                # then paste one JSON line per request
    {"v":"v1","id":1,"op":"init","payload":{"solverRef":"solver:solver-name@0.1.0","spec":{"C":1,"k":1,"q":1,"xAmb":0,"x0":0}}}
"""

import json
import math
import sys

# --------------------------------------------------------------------------- #
# protocol constants -- do not invent new ones
# --------------------------------------------------------------------------- #

PROTOCOL_VERSION = "v1"
KNOWN_OPS = ("init", "step", "checkpoint", "restore", "finalize")

#: a sub-step may not exceed 5% of the fastest relaxation time of the model
CEILING_FRACTION = 0.05

#: scale guard for relative residuals (avoids 0/0 on a quiescent start)
EPS = 1e-12

#: closed error-code vocabulary (references/05-solver-protocol.md section 4)
CODE_SPEC_INVALID = "SIMUFORGE_SPEC_INVALID"
CODE_DOMAIN_MISMATCH = "SIMUFORGE_DOMAIN_MISMATCH"
CODE_SOLVER_MISSING = "SIMUFORGE_SOLVER_MISSING"
CODE_NUMERIC = "SIMUFORGE_NUMERIC"

#: every numeric field this solver consumes. A present-but-unusable spec is an
#: error -- never a silent default (networkSource would lie otherwise).
NUMERIC_FIELDS = ("C", "k", "q", "xAmb", "x0")

#: metric keys. RENAME THEM to the variable names of your domain.json -- the
#: domain metric, the solver metric and the gate metric must be the same string,
#: otherwise the gate silently passes (it cannot find the metric = no violation).
METRIC_STATE = "x"
METRIC_SOURCE = "q_source"
METRIC_LOSS = "q_loss"
METRIC_RESIDUAL = "conservation_residual"
METRIC_SUBSTEPS = "substeps"
METRIC_MAX_ABS = "max_abs_x"


class ProtocolError(Exception):
    """A rejection that always carries a closed-vocabulary code."""

    def __init__(self, message, code=CODE_SPEC_INVALID):
        Exception.__init__(self, message)
        self.code = code
        self.message = message

    def as_error(self):
        return {"code": self.code, "message": self.message}


# --------------------------------------------------------------------------- #
# the model -- REPLACE ME
# --------------------------------------------------------------------------- #


class Model(object):
    """Placeholder plant state. One relaxed scalar with a source and a leak."""

    def __init__(self, spec):
        if not isinstance(spec, dict):
            raise ProtocolError("init requires a spec object; this solver has no "
                               "silent default plant")
        for key in NUMERIC_FIELDS:
            if key not in spec:
                raise ProtocolError("spec.%s is missing -- no silent default" % key)
            value = spec[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ProtocolError("spec.%s must be a number, got %r" % (key, value))
            if not math.isfinite(float(value)):
                raise ProtocolError("spec.%s must be finite, got %r" % (key, value))
        self.C = float(spec["C"])
        self.k = float(spec["k"])
        self.q = float(spec["q"])
        self.xAmb = float(spec["xAmb"])
        self.x = float(spec["x0"])
        if self.C <= 0.0:
            raise ProtocolError("spec.C must be > 0 (it is a capacity)")
        if self.k < 0.0:
            raise ProtocolError("spec.k must be >= 0 (it is a conductance)")

        self.nodes = tuple(spec.get("nodes") or ("node-1", "node-2", "node-3"))
        self.time = 0.0
        self.steps = 0
        self.substeps = 0
        self.work = 0.0
        self.residual = 0.0
        self.x0 = self.x

    # -- numerical helpers -------------------------------------------------- #

    def tau_min(self):
        """Fastest relaxation time of the model, in seconds."""
        return self.C / self.k if self.k > 0.0 else float("inf")

    def step_ceiling(self):
        """Largest sub-step the 5% rule allows, in seconds."""
        tau = self.tau_min()
        if math.isfinite(tau) and tau > 0.0:
            return CEILING_FRACTION * tau
        return 1.0

    # -- REPLACE ME: the only place that knows the ODE ---------------------- #

    def advance(self, dt):
        """Advance the model by dt seconds, sub-stepping to respect the 5% rule."""
        ceiling = self.step_ceiling()
        count = max(1, int(math.ceil(dt / ceiling)))
        h = dt / count
        for _ in range(count):
            # Evaluate every flux at the SUB-STEP START state, then apply.
            # Explicit Euler, fixed order of operations: reproducible bit for bit.
            source = self.q                                    # REPLACE ME
            loss = self.k * (self.x - self.xAmb)               # REPLACE ME
            self.x += ((source - loss) / self.C) * h           # REPLACE ME
            self.work += (source - loss) * h                   # same discretisation
        self.time += dt
        self.steps += 1
        self.substeps += count

        stored = self.C * (self.x - self.x0)
        scale = max(abs(self.work), EPS)
        self.residual = abs(self.work - stored) / scale

    # -- REPLACE ME: the only place that decides what a frame contains ------ #

    def metrics(self):
        """Return this frame's metrics. Keys must equal domain.json variable names."""
        return {
            METRIC_STATE: self.x,
            METRIC_SOURCE: self.q,
            METRIC_LOSS: self.k * (self.x - self.xAmb),
            METRIC_RESIDUAL: self.residual,
            METRIC_SUBSTEPS: float(self.substeps),
            METRIC_MAX_ABS: abs(self.x),
        }

    def assert_finite(self, metrics):
        """A NaN/Inf must never leave this process as if it were a number."""
        for key in sorted(metrics):
            value = metrics[key]
            if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise ProtocolError("metric %s is not finite: %r" % (key, value),
                                    CODE_NUMERIC)


# --------------------------------------------------------------------------- #
# protocol layer -- leave this alone
# --------------------------------------------------------------------------- #


class Session(object):
    """One solver session: the five ops and nothing else."""

    def __init__(self):
        self.model = None
        self.solver_ref = None
        self.seed = None
        self.network_source = None

    # -- ops --------------------------------------------------------------- #

    def init(self, payload):
        solver_ref = payload.get("solverRef")
        if not isinstance(solver_ref, str) or solver_ref == "":
            raise ProtocolError("init requires solverRef")
        supplied = payload.get("network")
        if supplied is None:
            supplied = payload.get("spec")
        model = Model(supplied)
        self.model = model
        self.solver_ref = solver_ref
        self.seed = payload.get("seed")
        # This solver has no built-in network to fall back to, so the honest
        # answer is always 'supplied'. Write 'default' only if you really do
        # fall back -- and then never record a plantRef (it would disguise
        # "I used default parameters" as "I used this plant").
        self.network_source = "supplied"
        metrics = model.metrics()
        model.assert_finite(metrics)
        return {
            "solverRef": solver_ref,
            "dt": 1.0,
            "nodes": list(model.nodes),
            "metrics": sorted(metrics),
            "networkSource": self.network_source,
            "stableStep": model.step_ceiling(),
        }

    def step(self, payload):
        model = self._require_model("step")
        t = payload.get("t")
        if isinstance(t, bool) or not isinstance(t, (int, float)):
            raise ProtocolError("step requires a numeric t")
        if not math.isfinite(float(t)):
            raise ProtocolError("step requires a finite t")
        dt = payload.get("dt", 1.0)
        if isinstance(dt, bool) or not isinstance(dt, (int, float)):
            raise ProtocolError("dt must be a positive number")
        dt = float(dt)
        if not math.isfinite(dt) or dt <= 0.0:
            raise ProtocolError("dt must be a positive number, got %r" % (dt,))
        model.advance(dt)
        metrics = model.metrics()
        model.assert_finite(metrics)
        return {"t": model.time, "index": model.steps, "metrics": metrics}

    def checkpoint(self, payload):
        model = self._require_model("checkpoint")
        # The full continuation state: state vector, clock, step counters, seed,
        # solverRef, and the RNG state (none here -- but keep the key honest).
        return {
            "checkpoint": {
                "solverRef": self.solver_ref,
                "seed": self.seed,
                "step": model.steps,
                "time": model.time,
                "substeps": model.substeps,
                "state": {METRIC_STATE: model.x, "x0": model.x0},
                "work": model.work,
                "residual": model.residual,
                "spec": {"C": model.C, "k": model.k, "q": model.q,
                         "xAmb": model.xAmb, "x0": model.x0},
                "rngState": None,
            }
        }

    def restore(self, payload):
        model = self._require_model("restore")
        checkpoint = payload.get("checkpoint")
        if not isinstance(checkpoint, dict):
            raise ProtocolError("restore requires a checkpoint object")
        if checkpoint.get("solverRef") != self.solver_ref:
            raise ProtocolError("the checkpoint belongs to another solverRef: %r != %r"
                               % (checkpoint.get("solverRef"), self.solver_ref))
        state = checkpoint.get("state")
        if not isinstance(state, dict) or METRIC_STATE not in state:
            raise ProtocolError("the checkpoint does not match this model "
                               "(state.%s is missing)" % METRIC_STATE)
        try:
            x = float(state[METRIC_STATE])
            x0 = float(state.get("x0", self.model.x0))
            model.time = float(checkpoint.get("time", 0.0))
            model.steps = int(checkpoint.get("step", 0))
            model.substeps = int(checkpoint.get("substeps", 0))
            model.work = float(checkpoint.get("work", 0.0))
            model.residual = float(checkpoint.get("residual", 0.0))
        except (TypeError, ValueError) as exc:
            raise ProtocolError("the checkpoint is unusable: %s" % (exc,))
        values = [x, x0, model.time, model.work, model.residual]
        if not all(math.isfinite(value) for value in values):
            raise ProtocolError("the checkpoint holds a non-finite value -- never "
                               "restore from it", CODE_NUMERIC)
        model.x = x
        model.x0 = x0
        return {"t": model.time, "index": model.steps}

    def finalize(self, payload):
        model = self.model
        if model is None:
            return {"steps": 0, "simulatedSec": 0.0, "metrics": {}}
        metrics = model.metrics()
        model.assert_finite(metrics)
        return {"steps": model.steps, "simulatedSec": model.time, "metrics": metrics}

    # -- plumbing ----------------------------------------------------------- #

    def _require_model(self, operation):
        if self.model is None:
            raise ProtocolError("%s before init" % operation)
        return self.model

    def handle(self, operation, payload):
        handlers = {
            "init": self.init,
            "step": self.step,
            "checkpoint": self.checkpoint,
            "restore": self.restore,
            "finalize": self.finalize,
        }
        handler = handlers.get(operation)
        if handler is None:
            raise ProtocolError("unknown op: %r (allowed: %s)"
                               % (operation, ", ".join(KNOWN_OPS)))
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            raise ProtocolError("payload must be an object")
        return handler(payload)


def handle_line(session, text):
    """Turn one input line into exactly one reply object. Never raises."""
    try:
        message = json.loads(text)
    except ValueError as exc:
        # id 0 is the honest answer: which call this was is unknowable, and
        # inventing an id would answer a live caller with someone else's payload.
        return {"v": PROTOCOL_VERSION, "id": 0, "ok": False,
                "error": {"code": CODE_SPEC_INVALID, "message": "not JSON: %s" % exc}}
    if not isinstance(message, dict):
        return {"v": PROTOCOL_VERSION, "id": 0, "ok": False,
                "error": {"code": CODE_SPEC_INVALID,
                          "message": "a request must be a JSON object"}}
    request_id = message.get("id", 0)
    if message.get("v") != PROTOCOL_VERSION:
        return {"v": PROTOCOL_VERSION, "id": request_id, "ok": False,
                "error": {"code": CODE_SOLVER_MISSING,
                          "message": "unsupported protocol version %r" % (message.get("v"),)}}
    try:
        payload = session.handle(message.get("op"), message.get("payload"))
    except ProtocolError as exc:
        return {"v": PROTOCOL_VERSION, "id": request_id, "ok": False,
                "error": exc.as_error()}
    except Exception as exc:  # noqa: BLE001 -- never let a crash look like a hang
        return {"v": PROTOCOL_VERSION, "id": request_id, "ok": False,
                "error": {"code": CODE_NUMERIC,
                          "message": "unhandled %s: %s" % (type(exc).__name__, exc)}}
    return {"v": PROTOCOL_VERSION, "id": request_id, "ok": True, "payload": payload}


def invoked_as_entry():
    """Python equivalent of the .mjs `invokedAsEntry()` guard.

    The stdio loop must not start when this file is imported as a module (tests
    import `Session`); importing must not steal the host's stdin.
    """
    return __name__ == "__main__"


def force_utf8_streams():
    """Host speaks UTF-8 JSON; a cp936 console would mangle Chinese metric names."""
    for stream in (sys.stdin, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass  # stream replaced by a test double, or already closed


def main(argv=None):
    del argv  # no CLI surface: everything arrives on stdin as protocol frames
    force_utf8_streams()
    sys.stderr.write("solver skeleton ready (protocol %s)\n" % PROTOCOL_VERSION)
    sys.stderr.flush()
    session = Session()
    for line in sys.stdin:
        text = line.strip()
        if text == "":
            continue
        reply = handle_line(session, text)
        # ensure_ascii=True keeps the frame bytes 7-bit, so no console encoding
        # can corrupt a frame on its way to the host.
        sys.stdout.write(json.dumps(reply) + "\n")
        sys.stdout.flush()
    return 0


if invoked_as_entry():
    sys.exit(main())
