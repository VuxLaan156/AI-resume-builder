# AI Resume Builder

## 1. Project Overview

AI Resume Builder is a multi-user, AI-powered application that helps
users create tailored resumes for specific job opportunities. Users
maintain a structured professional profile, upload supporting documents,
provide a target job description (JD), and select a resume template. The
system uses Retrieval-Augmented Generation (RAG) to retrieve relevant
information from the user's background and generate a resume aligned
with the target role.

The application is designed to make resume creation more efficient while
keeping the generated content grounded in the user's actual
qualifications and experience. It must not invent skills, employment
history, projects, education, or certifications.

### Architecture of candidate matching

```mermaid
flowchart TD
    A[Profile and documents] --> B[FastAPI]
    C[Job description] --> B
    B --> D[PostgreSQL records and document chunks]
    B --> E[JD extraction and validation]
    E --> F[Saved requirements]
    D --> G[BM25 keyword search]
    D --> H[Qdrant vector search]
    F --> G
    F --> H
    G --> I[Merge and rerank passages]
    H --> I
    I --> J[Assign evidence IDs]
    D -->|Profile fields| J
    F --> K[GPT requirement matching]
    J --> K
    K --> L[Validate IDs and resolve original quotes]
    L --> M[Matched, partial or unsupported]
```

On one synthetic candidate and 14 job descriptions, the [evidence ID benchmark](backend/tests/benchmarks/matching/results/14jd/evidence_ids/report.md) delivered 14 valid reports, up from 11. Correct decisions rose from 152 to 186 across 242 requirements. The experiment changed both the prompt and citation format. The [retrieval comparison](backend/tests/benchmarks/matching/results/14jd/top10/report.md) also tests five versus ten passages.

## 2. Project Objectives

-   Allow multiple users to register and manage their own accounts and
    professional profiles.
-   Store structured information about skills, work experience,
    projects, education, and certifications.
-   Accept uploaded personal documents and job description documents.
-   Extract and organize information from uploaded documents.
-   Use semantic retrieval to find relevant evidence for a target job.
-   Generate resumes tailored to a job description and a selected
    template.
-   Preserve generated resume content and, in a future extension,
    maintain version history.
-   Track document processing and resume-generation tasks.

## 3. Target Users

The system is intended for individuals who want to create or customize
resumes for job applications. Each user has an independent account and
should only be able to access their own profile, uploaded documents, job
descriptions, and resumes.

## 4. Main Features

### 4.1 User and Profile Management

Users can create an account and maintain a professional profile
containing personal and career information.

The profile may include: - Contact information and professional
summary. - Skills and proficiency information. - Work experience. -
Projects. - Education. - Certifications.

The structured profile in PostgreSQL is the main source of truth for the
user's professional information.

### 4.2 Document Upload and Processing

Users can upload documents in supported formats, such as PDF or DOCX.
Documents are managed through a common `Document` entity rather than
separate upload entities for each document category.

Two main document categories are planned:

-   **Personal information documents:** Existing resumes, certificates,
    academic transcripts, project descriptions, and other files
    containing information about the user.
-   **Job description documents:** Files containing a target position's
    responsibilities, requirements, and qualifications.

The document-processing pipeline is expected to: 1. Store the original
file and its metadata. 2. Extract text from the file. 3. Divide the
extracted text into smaller chunks. 4. Generate embeddings for the
chunks. 5. Store vector data and associated payloads in Qdrant. 6.
Extract structured information where appropriate. 7. Associate extracted
information with the relevant profile entities or a structured job
description.

Extracted information should be reviewed or validated before it changes
the user's structured profile. The system should preserve traceability
to the source document.

### 4.3 Job Description Management

Run `python -m alembic upgrade head` from the repository root before using
the JD endpoints. Both endpoints require HTTP Basic authentication.
Set `OPENAI_API_KEY` in the backend environment or `infrastructure/.env`.
Analysis sends the selected JD passages to OpenAI's GPT-5.4 mini using the
Responses API with `store=false`. Reading saved results makes no model call.

- `POST /job-descriptions/analyze` accepts either `{"text":"..."}` or
  `{"document_id":"<uuid>"}` for an uploaded job description owned by the
  caller. A successful response includes the analysis fields, the saved
  JD's `id`, and a nullable `source_document_id`.
- `GET /job-descriptions/{job_id}` returns the saved analysis and original
  extracted text in `description`. An unknown ID or another user's JD
  returns HTTP 404.

Each pasted JD creates a new record. Reanalyzing an uploaded document
updates its existing record without changing its ID. Failed analyses leave
the previous result intact. PostgreSQL stores the validated analysis and
citations in JSONB. A missing title remains null in the API and uses
`Untitled job description` in the non-null database title column.

The JD is used to identify relevant skills, qualifications, and
experience for resume customization.

### 4.4 RAG-Based Information Retrieval

The system uses Retrieval-Augmented Generation to find relevant
information from a user's professional background.

At a high level: 1. The target JD is analyzed. 2. Relevant profile
information and document chunks are retrieved. 3. Retrieved evidence is
supplied to the language model as context. 4. The model generates resume
content grounded in that evidence. 5. The generated content can be
checked for relevance and unsupported claims.

Qdrant is used for vector storage and semantic retrieval. PostgreSQL
remains responsible for structured application data and relationships.

#### Candidate–JD matching

Send an authenticated `POST /job-descriptions/{job_id}/match` with no body.
Use the ID returned by `POST /job-descriptions/analyze`. The endpoint reads
the saved analysis and recomputes the report on each request. It does not
save the report or generate a resume.

Each result preserves the JD requirement, priority, quote and page. The
report counts `matched`, `partial` and `unsupported` requirements. Partial
means some conditions remain unverified, such as years of experience.
Unsupported means no supporting evidence was found in the material reviewed.
One hybrid search selects up to five completed personal document chunks
for the entire JD, so relevant passages can be missed.

When requirements and candidate evidence exist, GPT-5.4 mini receives the
requirements, professional profile fields and retrieved passages through
the OpenAI API with `store=false`. This uses `OPENAI_API_KEY` and incurs
API charges. Account and contact fields are excluded, though free text
may contain personal information. Each profile field and retrieved passage
gets a request-local evidence ID. GPT selects IDs, and the server returns
the original field values or complete passages as quotes alongside the
profile record ID or document ID, chunk ID and available page number.
Unknown IDs, duplicate IDs within a decision and missing evidence for a
positive decision invalidate the report. Review the cited text to check
the model's interpretation.

### 4.5 Resume Generation and Templates

Use the authenticated `GET /resume-templates` endpoint to choose a template.
Submit `job_id` and `template_id` to `POST /resumes/generate`. The service
assigns employment and project records, checks evidence and quantities,
then saves the content and citation references separately in PostgreSQL.
Add `?llm_review=true` for an additional paid semantic review.
Use `GET /resumes` to list attempts and `GET`, `PATCH` or `DELETE` on
`/resumes/{resume_id}` to manage a saved resume. Browser PDF export is planned.

#### Resume generation evaluation

The [14-job development benchmark](backend/tests/benchmarks/resume/assigned/quality.md)
replayed saved GPT-5.4 mini responses through the default service using a
single synthetic candidate. All 14 drafts parsed, all 217 citation references
resolved, and 13 resumes passed validation. The revised prompt and server-side
record assignment reduced record or section mismatches from 59 to zero.

The 13 accepted resumes preserved 91/91 checked profile fields. An assistant
audit found five unsupported claims among 172 accepted claims. It credited
70 of 82 reference-matched requirements across the full set, counting the
rejected job as zero. These judgments have no independent human review.

With the original local snapshots and a migrated test database available,
run `python -m backend.tests.benchmarks.resume.evaluate_quality` from the
repository root. This replays both validation modes with database changes
rolled back and no additional API charges. The [per-job results](backend/tests/benchmarks/resume/assigned/quality.csv)
are available without local snapshots.

### 4.6 Future Extensions

The following capabilities are recommended extensions and are not
assumed to be implemented in the initial database design:

-   **Resume versioning:** Store each generated or edited version so
    older resumes remain unchanged when a profile is updated.
-   **Generation-job tracking:** Track stages and statuses such as
    pending, processing, completed, or failed.
-   **Improved review and validation:** Identify unsupported claims and
    allow users to correct extracted information.
-   **Additional document categories:** Extend document classification
    without creating a separate upload table for every category.

## 5. High-Level System Architecture

The proposed architecture consists of the following components:

  -----------------------------------------------------------------------
  Component                           Responsibility
  ----------------------------------- -----------------------------------
  React + TypeScript frontend         User interface for account
                                      management, profile editing,
                                      uploads, JD input, template
                                      selection, and resume review

  FastAPI backend                     Exposes application APIs and
                                      coordinates business logic

  PostgreSQL                          Stores users, profiles, structured
                                      professional information,
                                      documents, job descriptions,
                                      resumes, and related metadata

  Qdrant                              Stores vector embeddings and
                                      payloads for semantic retrieval

  RAG / orchestration layer           Coordinates document retrieval,
                                      context preparation, and AI
                                      generation

  Language model provider             Analyzes job requirements and
                                      generates resume content

  Document-processing tools           Extract text from uploaded files
                                      and prepare content for retrieval

  PDF-generation component            Renders the selected resume
                                      template into an exportable
                                      document
  -----------------------------------------------------------------------

The initial technology choices include: - **Frontend:** React and
TypeScript. - **Backend:** Python and FastAPI. - **Relational
database:** PostgreSQL. - **Vector database:** Qdrant. - **ORM and
migrations:** SQLAlchemy and Alembic. - **AI orchestration:** LangChain
and LangGraph. - **Model access:** A supported LLM API or a local model
through Ollama. - **Document processing:** Tools such as PyMuPDF and
python-docx. - **PDF generation:** HTML/CSS templates rendered to PDF,
for example with Playwright.

These are proposed technology choices; exact versions and provider
selections should be confirmed during implementation.

## 6. Database Overview

The database is designed for a multi-user application. Each user's
records must be associated with an owner and protected by authorization
checks.

### 6.1 Core Entities

  -----------------------------------------------------------------------
  Entity                              Purpose
  ----------------------------------- -----------------------------------
  `User`                              Stores account information such as
                                      username, email, and authentication
                                      data

  `Profile`                           Stores the user's personal and
                                      professional profile

  `Skill`                             Stores skills associated with a
                                      profile

  `WorkExperience`                    Stores employment history

  `Project`                           Stores personal, academic, or
                                      professional projects

  `Education`                         Stores educational background

  `Certification`                     Stores certificates and issuing
                                      information

  `Document`                          Stores metadata for every uploaded
                                      file, including its category and
                                      processing status

  `ExtractedData`                     Stores intermediate information
                                      extracted from source documents, if
                                      retained in the design

  `DocumentChunk`                     Stores chunk metadata and the
                                      corresponding Qdrant point
                                      identifier

  `JobDescription`                    Stores structured job information
                                      extracted from a JD document or
                                      entered manually

  `Resume`                            Stores a generated resume and its
                                      relationships to the user, JD, and
                                      template

  `ResumeTemplate`                    Stores available resume templates
                                      and their presentation data
  -----------------------------------------------------------------------

### 6.2 Main Relationships

The intended relationships include:

-   One user has one profile.
-   One user can upload many documents.
-   One profile can have many skills, work experiences, projects,
    education records, and certifications.
-   One document can produce many extracted-data records and document
    chunks.
-   One JD document can produce at most one structured job-description
    record in the initial design.
-   One user can manage many job descriptions and resumes.
-   One job description can be associated with many resumes.
-   One resume template can be used by many resumes.

Exact optionality, uniqueness, and foreign-key placement must be
finalized in the ERD before database migrations are created.

### Apply the local schema

From the repository root, set `POSTGRES_PASSWORD` in `infrastructure/.env`
using `infrastructure/.env.example` as a starting point. With Docker
Desktop running and the backend dependencies installed, run:

```powershell
docker compose -f infrastructure/docker-compose.yml up -d --wait postgres
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

Alembic uses the local Compose settings by default. Set `DATABASE_URL` in
the shell to use a different SQLAlchemy PostgreSQL connection URL.
FastAPI uses the same connection settings. With the API running,
`GET /ready` checks that it can query the profiles table, while
`GET /health` checks that the API process responds.
The migrations create profiles first, then documents and review records,
then job descriptions, templates, and resumes.

A job description may link to one uploaded JD owned by the same user.
A resume may link to a job description owned by the same user and always
requires a template. Deleting the linked JD or source document clears the
optional reference. Deleting a document removes its chunk metadata and
extracted proposals. The upload service must clean up the original file
and Qdrant points separately.

Extracted data starts as a pending proposal. The application must review it
before applying changes to a profile and enforce ownership on reads and
writes. The chunk point ID stays empty until indexing. A completed resume
requires a stored content snapshot and generation time.

### 6.3 PostgreSQL and Qdrant Responsibilities

**PostgreSQL** stores authoritative structured data, including user
accounts, profile information, job descriptions, resume records,
document metadata, and relationships.

**Qdrant** stores vector embeddings and payloads used for semantic
search. PostgreSQL can store the corresponding Qdrant point IDs and
document-chunk metadata.

Vector embeddings should not be treated as ordinary relational
attributes. The embedding model and vector dimension should be selected
before creating the Qdrant collection.

## 7. Main Application Workflow

1.  **Registration:** A user creates an account and a profile.
2.  **Profile setup:** The user enters professional information manually
    or uploads personal documents.
3.  **Document processing:** The backend extracts text, creates chunks,
    generates embeddings, and stores retrieval data.
4.  **Profile validation:** Extracted information is reviewed and mapped
    to structured profile entities.
5.  **Job input:** The user uploads a JD document or enters a job
    description.
6.  **JD processing:** The system extracts and structures the job title,
    company, responsibilities, and requirements.
7.  **Evidence retrieval:** The RAG pipeline retrieves relevant profile
    information and supporting document chunks.
8.  **Resume generation:** The language model generates tailored content
    using the retrieved evidence and target JD.
9.  **Review:** The user checks and edits the generated resume.
10. **Export:** The system renders the resume using the selected
    template and provides an exportable document.

## 8. Data Integrity, Privacy, and Reliability

The system should follow these principles:

-   **User data isolation:** Every user-owned record must be protected
    by backend authorization and ownership checks.
-   **Truthful generation:** Generated resumes must not claim
    qualifications that are not supported by the user's profile or
    source documents.
-   **Source traceability:** Extracted information should be traceable
    to the document from which it originated.
-   **Validation before updates:** Document extraction should not
    silently overwrite existing profile data.
-   **Persistent storage:** Uploaded files and database records should
    use persistent storage appropriate to the deployment environment.
-   **Secret management:** Database passwords, API keys, and other
    secrets must be kept outside source control.
-   **Controlled migrations:** Database schema changes should be managed
    through Alembic migrations.
-   **Failure handling:** Document processing and resume generation
    should record errors and processing states so failed tasks can be
    retried or investigated.

## 9. Development Scope and Suggested Implementation Order

A practical implementation sequence is:

1.  Finalize the ERD, cardinalities, primary keys, foreign keys, and
    constraints.
2.  Set up PostgreSQL and Qdrant with Docker Compose.
3.  Configure FastAPI, SQLAlchemy, and Alembic.
4.  Implement authentication and user/profile CRUD operations.
5.  Implement structured profile entities.
6.  Implement document upload, storage, text extraction, and processing
    status.
7.  Implement chunking, embedding generation, and Qdrant retrieval.
8.  Implement job-description management and analysis.
9.  Implement RAG-based resume generation.
10. Implement resume templates, review, and PDF export.
11. Add version history, generation tracking, testing, and deployment
    improvements.

## 10. Project Summary

AI Resume Builder is a multi-user application that combines structured
professional-profile management with RAG-based document retrieval and
AI-assisted resume generation. Users provide their professional
information and a target job description; the system retrieves relevant
evidence, generates tailored resume content, and renders it through a
selected template.

The key architectural distinction is that PostgreSQL is the source of
truth for structured application data, while Qdrant supports semantic
retrieval over document content. This separation provides a foundation
for a maintainable system that can scale its document-processing and
resume-generation capabilities over time.
