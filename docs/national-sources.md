# National population and climate sources

Live panel releases use these official or openly licensed method inputs. Raw files stay out of git. Rebuild with the scripts in `worker/population.py` and `worker/weights.py`, then pin the processed checksums.

## District population

- **Source.** INEI, *Perú: Población Total Proyectada al 30 de junio de cada año, según Departamento, Provincia y Distrito, 2018-2026*.
- **Publication page.** [gob.pe 6894980](https://www.gob.pe/institucion/inei/informes-publicaciones/6894980-peru-poblacion-total-proyectada-al-30-de-junio-de-cada-ano-segun-departamento-provincia-y-distrito-2018-2026) (imprint 31 December 2025).
- **File.** [2018-2026 workbook](https://cdn.www.gob.pe/uploads/document/file/8261096/6894980-peru-poblacion-total-proyectada-al-30-de-junio-de-cada-ano-segun-departamento-provincia-y-distrito-2018-2026.xlsx).
- **Pinned SHA-256.** `9436df29b883fd4a9db3705040a6668ff4efe7047c2643249b6b6bedd90d5c8b`.
- **Processed table SHA-256.** `5588dcaedcaa107355ac03e0dc3402f88e983f2cc7fff6259f96afb38d5d62d4`.
- **Measure.** `Población Total` at 30 June, including estimated census omission ([ADR-0001](adr/0001-inei-total-population-denominator.md)).
- **`available_at`.** `2026-02-19T05:54:42Z`, the digest-matched capture recorded in ADR-0001. Issue weeks whose cutoff is earlier cannot use this release.
- **Coverage.** 1,892 district rows and 25 departments. `160405` Santa Rosa de Loreto has values from 2025. A year printed as *Distrito creado* stays null. `120307` is absent from this workbook and from the live Observatorio roster notes in the map; the panel reports it as missing rather than writing zero.

Rebuild:

```sh
uv run --locked --extra worker python -m worker.population --download --output data/national-reference
```

The command refuses a workbook whose bytes differ from the pinned checksum.

## Climate weights

- **Boundaries.** INEI IDE district layer, [Distrito.rar](https://ide.inei.gob.pe/files/Distrito.rar). RAR SHA-256 `ae22428029000d801b3d68afd0914ba94ca40a789a9b56231f6131a75abb9654`. Extracted `DISTRITO.gpkg` SHA-256 `b4b6485e4161ce4413bf118f39411071f7627d979a4c271acb35103f1d3e2756`. 1,890 polygons.
- **Population grid.** GHS-POP R2023A, epoch 2020, 3 arc-seconds, CC BY 4.0 (JRC). The official JRC FTP was unavailable on 28 December 2026; the rebuild window-reads the same grid from the public COG `https://s3-west.nrp-nautilus.io/public-population/ghs-pop-2020-cog.tif` through `/vsicurl/`, writes a float32 Peru mosaic in blocks, and caches it under the panel volume. If the remote window read fails, the worker downloads the COG to that cache with retries and reads the local file.
- **Rule.** Population-weighted mean with nearest-land reassignment, matching the pilot decision in ticket #24. ERA5-Land uses the 0.1° grid; CHIRPS v3 uses 0.05°.
- **Pinned weights.** ERA5-Land `643f934708603acd14651c54f43e0c68912f706ece49a5c52fb250d9efe70787`. CHIRPS `484734e18066bd16cbcea2046e5cc57d7b0a429ab4a823a8ea01012ae56533b9`. The blocked float32 rebuild matches the previous tables within 6e-9.
- **Gaps.** The IDE file has 1,890 polygons. `130112` Alto Trujillo and `160405` Santa Rosa de Loreto are absent, so they have no climate weights. The live Observatorio roster is 1,891 districts and includes `130112`; that is the district that stays without climate in a 1,890/1,891 fill. `160405` is not on that live roster. Those panel cells stay null.

## Weather downloads

ERA5-Land continues to use `DENGUE_CDS_KEY`. The submitter requests the national box `[0.0, -81.6, -18.5, -68.6]` into `weather/national` and keeps the existing pilot queue for the training checkpoint. Requests stay one at a time. CHIRPS remains a public read. No new credential is required.

If `DENGUE_CDS_KEY` is absent, the national ERA5 path stays unimplemented at runtime: the code and fixture tests are in place, and live national temperature and humidity wait for the production key already used by the pilot worker.

The panel container builds this reference on first start. See [worker.md](worker.md).
