# Hardware

| Component | Role | Status |
|---|---|---|
| Deye SUN-5K-SG03LP1-EU | Existing inverter and Modbus master | Existing installation |
| Eastron SDM230-Modbus | Grid meter and Modbus slave | Existing installation |
| Orange Pi Zero 3 | PoE-powered edge computer | Installed; native grid and OCI inverter runtime demonstrated |
| CP2104 / MAX485ESA adapter | Initial candidate | Rejected for initial operational tap: isolation and TX inhibition unverified |
| Waveshare USB TO RS485/422 | Receive-only tap used in reference installation | Functional reception demonstrated; powered loading and bench verification open |

Existing bus length is approximately 10 m; recorded operational tap approximately 80 cm. No external termination was reported. Internal termination is not fully established; observed serial profile is 9600 baud, 8N1. The initial adapter measured approximately 122 ohms between A and B on the bench, consistent with a possible termination resistor, not proof of its circuit.

The installed reference receiver uses the separate RS422 receive pair only, with TX terminals disconnected. This is an experimental topology, not a transferable electrical safety certification. Verify termination settings, receiver loading, polarity, reference/common-mode requirements and behavior when powered and unpowered before installation. Do not assume PE is signal ground. Installation near mains requires appropriate isolation and qualified handling. Never inject test traffic into the operational bus.
