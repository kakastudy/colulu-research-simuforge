import numpy as np
import pandas as pd

from agentic_soft_sensing.lifecycle.gate import OutputGate
from agentic_soft_sensing.models.baselines import PersistenceModel


def test_persistence_uses_last_released_label():
    model = PersistenceModel()
    X = pd.DataFrame({"last_si": [0.4, 0.5]})
    model.fit(X, np.array([0.5, 0.6]))
    assert np.allclose(model.predict(X), [0.4, 0.5])


def test_output_gate_rejects_nonfinite_and_wrong_shape():
    assert OutputGate.validate(np.array([1.0, 2.0]), 2).accepted
    assert not OutputGate.validate(np.array([1.0, np.nan]), 2).accepted
    assert not OutputGate.validate(np.array([1.0]), 2).accepted
