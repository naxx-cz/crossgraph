# Legacy Kubernetes sample

These manifests still run CrossGraph on port **8000**, matching the CLI default.

The current copy-paste set for Docker / agent harnesses lives in [`deploy/kubernetes/`](../kubernetes/) and listens on port **8080**.

```bash
kubectl apply -k deploy/k8s
```
