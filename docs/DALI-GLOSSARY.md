# DALI glossary

*The vocabulary of a controlled clinical information research apparatus*

**Version 1.0 · December 6, 2026 · Checkpoint D.7**

Not an exhaustive FHIR glossary, but the concepts that actually matter to the machinery we’ve built. Some are new to MediLacra, some are extensions of earlier work, and some are familiar interface engineering concepts wearing FHIR clothes.

## The information lifecycle

```mermaid
flowchart LR
 R["Reality<br/>What happened"] --> D["Documentation<br/>What was recorded"]
 D --> A["Attachment<br/>What is available"]
 A -->|Projection and transformation| F["FHIR<br/>How it is represented"]
 F --> P["Persistence<br/>What is retained"]
 P --> O["Observation<br/>What we found"]
```

Conceptual reading aid: these are information stages, not proposed software modules.

## Contents

1. [Reality and clinical documentation](#1-reality-and-clinical-documentation)
2. [Experimental manipulation](#2-experimental-manipulation)
3. [FHIR transformation](#3-fhir-transformation)
4. [FHIR information objects](#4-fhir-information-objects)
5. [Semantic preservation](#5-semantic-preservation)
6. [Exchange and persistence](#6-exchange-and-persistence)
7. [Observability and experimental evidence](#7-observability-and-experimental-evidence)
8. [Validation versus verification](#8-validation-versus-verification)

Scope: current DALI concepts through D.6; glossary prepared during D.7. Existing capabilities, limitations and working definitions are preserved.

## 1. Reality and clinical documentation

These are probably the most important concepts to establish before getting deeper into FHIR.

| Term | Meaning in DALI |
|---|---|
| **Synthetic reality** | The underlying facts and events of our simulated world, independent of what anybody records. |
| **Clinical event** | Something that happened, such as medication administration or an allergic reaction. |
| **Clinical assertion** | A recorded statement about a patient, event or clinical condition. It may be correct, incorrect, incomplete or uncertain. |
| **Clinical workflow** | The simulated process through which events become documented clinical information. |
| **Clinical documentation** | The resulting collection of recorded assertions. |
| **Information source** | The origin of an assertion, such as a clinician’s observation or a patient’s reported history. |
| **Clinical history** | A related sequence of clinical events over time. |
| **Longitudinal record** | The documentation accumulated about a patient across multiple events and encounters. |

### Event versus assertion

```mermaid
flowchart TD
 R["Reality<br/>Patient experiences nausea after taking amoxicillin."] -->|Clinical workflow| D["Documentation<br/>Patient has a recorded amoxicillin allergy."]
```

Both statements can coexist in DALI. The second is a fact about what was recorded, not necessarily a correct clinical interpretation of the first.

That’s a significant evolution of the original MediLacra generators.

## 2. Experimental manipulation

This is the intellectual descendant of Disco Inferno.

| Term | Meaning in DALI |
|---|---|
| **Baseline** | The original clinical documentation against which experimental changes are compared. |
| **Attachment** | The selected clinical information made available for downstream processing. Not necessarily a literal file attachment. |
| **Mutation** | A deliberate change to the attached clinical information. |
| **Scenario** | A configured clinical history and experimental variation, with defined expectations. |
| **Projection** | Selecting and preparing permitted information for a particular representation. |
| **Information boundary** | The separation between information that exists and information a particular system is permitted to access. |
| **Controlled defect** | An intentionally introduced omission, duplication, contradiction or other documentation problem. |
| **Corpus** | A collection of experimental cases used for systematic testing. |

### One baseline, multiple attachments

```mermaid
flowchart TD
 B["Baseline documentation<br/>Original clinical record"]
 B -->|Controlled variation| A["Attachment A<br/>Unmodified"]
 B -->|Controlled variation| M["Attachment B<br/>Missing information"]
 B -->|Controlled variation| C["Attachment C<br/>Conflicting information"]
```

The attachment mechanism is important because we can experiment on the documentation without altering the original documentation or reality.

## 3. FHIR transformation

This is probably the most unfamiliar vocabulary.

| Term | Meaning |
|---|---|
| **Logical model** | A formally defined structure for information that does not have to correspond to a standard FHIR resource type. |
| **StructureDefinition** | A FHIR artifact defining a data structure and its constraints. |
| **StructureMap** | A FHIR artifact containing transformation instructions between data structures. |
| **FHIR Mapping Language (FML)** | The language used to express mapping rules. |
| **ConceptMap** | A FHIR artifact describing relationships between concepts in different coding systems or sets of concepts. |
| **Matchbox** | The external software that executes our mappings and performs FHIR validation. |
| **Cardinality** | How many instances of an element are permitted or required. |
| **Data type** | The kind of value an element contains: string, date, identifier, reference, coded concept, etc. |
| **Profile** | A set of additional constraints or requirements applied to a FHIR resource or datatype. |

StructureDefinitions and StructureMaps are themselves FHIR resources. We’re using parts of the FHIR specification to define and execute transformations into other FHIR resources.

```mermaid
flowchart TD
 S["StructureDefinition<br/>Describe the shape"] --> M["Matchbox<br/>Execute the instructions"]
 T["StructureMap<br/>Describe the transformation"] --> M
```

In interface engineering terms, think of the distinction between a schema, a transformation map, and the interface engine executing that map.

Reference: HL7 FHIR R4 — [StructureDefinition](https://hl7.org/fhir/R4/structuredefinition.html); [StructureMap](https://hl7.org/fhir/R4/structuremap.html).

## 4. FHIR information objects

| Term | Meaning |
|---|---|
| **Resource** | An individual standardized information object. |
| **Resource type** | The class of that object, such as Patient or Observation. |
| **Resource ID** | The logical identity of a particular resource on a FHIR server. |
| **Identifier** | A business identifier, such as an MRN or accession number. |
| **Reference** | A relationship from one resource to another, usually identifying its target. |
| **Bundle** | A FHIR resource that contains a collection of resources. |
| **Transaction Bundle** | A Bundle containing instructions for a server to process operations together, atomically. |
| **Extension** | A defined mechanism for expressing information beyond the standard elements. |
| **Canonical URL** | A stable identifier for a definitional artifact, such as a profile or mapping definition. |

### Resource ID versus identifier

This is worth repeating because of the earlier MPI work.

| Patient resource ID | Business identifiers |
|---|---|
| `Patient/patient-001` | MRN: 837291; Medicaid ID: 729182 |

Referenced from an Encounter: `subject.reference = Patient/patient-001`.

The resource identity, the patient’s business identifiers, and the references connecting clinical records are distinct mechanisms.

## 5. Semantic preservation

These are some of the most interesting definitions specific to what we’ve built in DALI.

| Term | Meaning |
|---|---|
| **Native representation** | Source information represented using an existing standard FHIR element. |
| **Residual information** | Source information that cannot be adequately expressed by the native mapping but is retained separately. |
| **ClinicalSourceResidual** | DALI’s custom FHIR extension for carrying residual source information. |
| **Introduced information** | Information added during transformation that was not present in the permitted source. |
| **Transformation policy** | Configured rules governing how the mapping handles particular representation problems. |
| **Strict policy** | DALI’s policy that avoids configured workflow defaults, even when their absence produces validation errors. |
| **Workflow policy** | DALI’s policy that permits explicitly configured defaults required for the intended workflow. |
| **Independent decoder** | Our mechanism for reconstructing clinical assertions from the actual FHIR output rather than trusting the mapping process. |

### Native and residual information

```mermaid
flowchart TD
 S["Source clinical information<br/>Permitted source assertions"] --> N["Native fields<br/>Standard FHIR representation"]
 S --> R["Residual extension<br/>Additional source information"]
 N --> F["FHIR resource<br/>Combined representation"]
 R --> F
```

Information can be represented in both native fields and residual extensions.

The residual mechanism allows us to distinguish information that doesn’t fit the standard native representation from information that has actually been lost.

It does not guarantee that another FHIR application knows how to interpret that information.

## 6. Exchange and persistence

| Term | Meaning |
|---|---|
| **FHIR endpoint** | The network address through which a FHIR service is accessed. |
| **HAPI FHIR** | Open-source Java FHIR tooling; we use its JPA server as a receiving system and repository. |
| **JPA** | Java Persistence API, the persistence mechanism used by the HAPI JPA implementation. |
| **Persistence** | Retaining data beyond the lifetime of the process that received it. |
| **CapabilityStatement** | A FHIR resource describing the capabilities of a system. |
| **Readback** | Retrieving previously submitted resources to inspect what the receiver stored. |
| **Idempotence** | Repeating an operation produces the same intended effect rather than accumulating unintended changes. |
| **Resource version** | A particular stored revision of a resource. |
| **Bulk export** | Retrieval of a large collection of FHIR resources, typically asynchronously. |
| **NDJSON** | Newline-delimited JSON: one JSON object per line. |

### Established versus available capability

We’ve already experimentally demonstrated repeat submission without creating additional resources or resource versions in our particular HAPI setup.

Bulk export is an available HAPI capability, but we haven’t yet established its operation in our specific installation.

## 7. Observability and experimental evidence

A lot of DALI’s complexity comes from this vocabulary rather than from FHIR itself.

| Term | Meaning |
|---|---|
| **Execution record** | A saved account of a particular operation, its inputs, outputs and results. |
| **Execution ID** | A unique identifier for an individual execution attempt. |
| **Lineage** | The relationship between an artifact and the inputs or operations that produced it. |
| **Provenance** | Information about the origin and production of an artifact or assertion. |
| **Determinism** | The same controlled inputs and configuration produce the same intended output. |
| **Canonicalization** | Normalizing a representation according to defined rules so equivalent outputs can be compared consistently. |
| **Checksum** | A computed value used to detect changes to an artifact. |
| **SHA-256** | The cryptographic hash algorithm we use to fingerprint artifacts. |
| **Manifest** | An inventory describing the contents and relationships of an evidence package. |
| **Immutable record** | A historical record intended to remain unchanged after creation. |
| **Negative control** | An intentionally defective test input used to establish whether verification mechanisms detect the defect. |
| **Research archive** | A portable package of artifacts and evidence that supports independent inspection and reproduction. |

## 8. Validation versus verification

These distinctions deserve their own pile of definitions.

| Term | Question being answered |
|---|---|
| **Structural validation** | Does the FHIR conform to the applicable structural rules? |
| **Terminology validation** | Are the codes valid within their stated terminology and applicable constraints? |
| **Referential integrity** | Do the references resolve to the intended resources? |
| **Information preservation** | Did the available source information survive the transformation? |
| **Experimental verification** | Did the resulting information exhibit the independently specified expected behavior? |
| **Clinical validity** | Is the represented clinical information medically meaningful and appropriate? |

A FHIR resource can be structurally valid and contain incorrect clinical information. An intentionally defective resource can fail structural validation while successfully satisfying the expectations of a research experiment.

**Valid FHIR is not synonymous with good clinical data.**

## The vocabulary most worth internalizing

| Concept | Mental handle |
|---|---|
| Reality | What happened. |
| Assertion | What was claimed. |
| Documentation | What was recorded. |
| Attachment | What information was made available. |
| Projection | What information was selected and prepared. |
| Transformation | How information was re-expressed. |
| Persistence | What was retained. |
| Observation | What we independently found. |
| Evidence | What supports our conclusions. |

These are working definitions for understanding our existing apparatus, not proposed software modules or a new repository organization.

Notice how few of these core concepts actually depend on FHIR. Most describe the lifecycle of information itself. FHIR is one representation we happen to be experimenting with.
