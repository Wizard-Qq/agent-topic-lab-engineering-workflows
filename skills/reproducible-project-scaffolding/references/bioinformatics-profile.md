# Bioinformatics profile

The profile adds Bioconda-aware channel ordering, common command-line tools, a data manifest, provenance expectations for large external datasets, and optional Snakemake or Nextflow workflow adapters. Select a workflow engine only when the analysis graph justifies one.

For every input dataset record accession or stable URI, SHA-256 when technically possible, byte size, reference assembly/database version, license, access class, and retrieval date. Never commit patient identifiers, credentials, signed URLs, or controlled raw data.

Container tags, reference genomes, annotation databases, and indexes are all versioned inputs. Record them explicitly.
