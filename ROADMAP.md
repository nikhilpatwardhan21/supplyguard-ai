# SupplyGuard AI roadmap

Each phase ends with a working demonstration and repeatable checks.

- [x] **0. Repository setup** Verify GitHub, inventory tools and prepare project documentation and ignore rules.
- [x] **1. Foundation** Start FastAPI, React and PostgreSQL with pgvector. Verify migrations, health checks, authentication and role boundaries.
- [ ] **2. Ingestion** Import real and seeded synthetic data separately. Preview mappings, report rejected rows and preserve sources.
- [ ] **3. Quality checks** Profile columns, explain score components and validate anomaly detection against known errors.
- [ ] **4. Product matching** Compare lexical and hybrid retrieval on identical held-out groups. Review false matches in the UI.
- [ ] **5. Remediation** Resume an interrupted investigation, review evidence and apply a versioned correction exactly once.
- [ ] **6. SQL copilot** Compile validated plans, run read-only analytics and compare results against independent reference queries. Test follow-ups and access controls.
- [ ] **7. Operations** Demonstrate pipeline diagnostics, exports and estimates with explicit cost assumptions.
- [ ] **8. Release checks** Exercise the complete demo from a fresh checkout. Publish measured results, setup instructions and limitations.
