"""Knowledge graph (KG): a secondary evidence source for RAG, stored in Neo4j. Off by default.

Phase A holds only the foundation: settings, the access-metadata model, the Neo4j connection, the versioned schema and a health check.
Nothing here ingests data, searches the graph or touches RAG. PostgreSQL stays the store for documents, chunks and embeddings; the
graph keeps only entities, relationships, metadata and pointers back to chunks.
"""
