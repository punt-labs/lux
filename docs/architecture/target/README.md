# Target Architecture Docs

These documents state the architecture Lux is designed to have. On a design
conflict with any other document, [target.md](./target.md) wins.

- [target.md](./target.md): canonical target summary
- [topology.md](./topology.md): process roles, replication, deployment
- [crosshost.md](./crosshost.md): multi-Hub addressing and cross-host
  transport and trust
- [room-mesh.md](./room-mesh.md): direct Room sharing and discovery (DES-182)
- [ui-model.md](./ui-model.md): authoritative UI object model
- [element-contract.md](./element-contract.md): normative Element contract
- [introspection-api.md](./introspection-api.md): verification and control
  tools

The identity ladder, multi-Hub aggregation, and cross-host transport and
trust model (DES-089, DES-090) are specified in
[system.tex](../system.tex) §"Identity, Addressing, and Multi-Hub
Topology" and §"Cross-Host Transport and Trust", not in a standalone target
document.

For the architecture of the shipped code, use [system.tex](../system.tex).
