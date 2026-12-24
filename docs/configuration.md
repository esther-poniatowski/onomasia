---
tags:
  - specification
index: "[Onomasia documentation](docs/_index.md)"
aliases:
  - Configuration
---
# Configuration

Each consumer holds its configuration in the file `onomasia.yml`, at one of the places that [Hodegos](https://github.com/esther-poniatowski/hodegos/blob/main/docs/specification.md) searches: its root, the subfolder `.config/`, or the subfolder `config/`. A file kept in another folder, such as `config/tools/`, is named by the option `--config`. Without that option, Onomasia reads the one place that holds the file, and stops with an error naming both when two places hold one. The configuration holds every value needed by Onomasia from the consumer, and its seven sections answer seven questions:

- where the records of the consumer live;
- which value sets the records use;
- how the symbols are named and printed;
- which outputs the build writes;
- how severely each check reports;
- which texts are checked, and how they are read;
- how far the imports of a record may reach.

The packaged file `data/defaults.yml` supplies the vocabulary, the typography and the severities of a consumer that declares none. Onomasia stops at the first invalid value of the configuration, and names its key path. The following values are rejected:

- a file lying outside the root of the consumer;
- a `_schema` absent or other than `onomasia:configuration@1`, or a retired `schema_version`;
- an unknown key, a missing required key, or a value of the wrong type;
- a `default_status` absent from the statuses;
- an unknown product, or the removed product `term-table`;
- `digit_names` other than ten words of letters;
- a check absent from the catalog, or a severity other than `error`, `warning` and `off`;
- a path under `texts` naming no file, or a glob of `texts.paths` or `texts.exclude` leaving the root;
- a kind of `texts.masked` or `texts.math` unknown to Merismos, or a syntax file unreadable by Merismos;
- a limit under `imports` other than a positive integer;
- two states selected for one repository, or a repository of the section `resolution` of Anagraphe naming the consumer itself, rejected at the first import into another repository.

## Keys

The schema `configuration.v1.schema.yml`, in the package folder `data/schemas`, publishes the contract `onomasia:configuration@1`, against which a consumer can validate its `onomasia.yml`.

The file names its format under `_schema: onomasia:configuration@1`, as its first key, then declares seven optional sections, whose keys are the following:

| Key | Content | Default |
| --- | --- | --- |
| `records.glossaries`, `records.notations`, `records.overlays` | the globs of the records of each format, relative to the root | no record |
| `records.exclude` | the globs or folders left out of every format | none |
| `vocabulary.statuses` | each status, with `requires_replacement`, and under `in_texts` the severities `term` and `rule` of its [effect on texts](formats.md#^statuses) | `candidate`, `in-use`, `ratified`, `superseded`; only `superseded` requires a replacement |
| `vocabulary.default_status` | the status of an entry declaring none | `in-use` |
| `vocabulary.contexts` | each dimension of the contexts, with its values | no dimension |
| `vocabulary.relations` | the relations admitted between terms | `narrows`, `broadens` |
| `typography.base_placeholder` | the placeholder of the base in a template | `{{base}}` |
| `typography.macro_prefix` | the prefix of derived macro names | `ono` |
| `typography.digit_names` | the ten words replacing the digits 0 to 9 in a derived name | `Zero` to `Nine` |
| `typography.maximum_parameters` | the largest number of parameters of a macro | 9 |
| `build.denotes_targets` | the documents of denotes targets read by the build, relative to the root | none |
| `build.outputs` | the outputs to write | none |
| `checks.<check>` | the severity of a check: `error`, `warning` or `off` | the severity in the catalog |
| `texts.anagraphe` | the configuration of Anagraphe, relative to the root, whose section `bindings` names the keys of the roles `onomasia.glossary`, `onomasia.notation` and `onomasia.audiences` | required |
| `texts.paths` | the globs of the texts, relative to the root | required |
| `texts.exclude` | the globs or folders left out of the texts | none |
| `texts.scope_table` | the scope table relating the audiences, relative to the root | each audience relates to itself only, and no audience is checked |
| `texts.masked` | the kinds of Merismos masked before prose is matched | frontmatter, code, mathematics and link destinations |
| `texts.math` | the kinds of Merismos holding the mathematics checked against the notations | inline and display mathematics |
| `texts.determiners` | the words admitted, one at most, before the slot of a frame | `the`, `a`, `an`, `this`, `that`, `these`, `those`, `each`, `every`, `its`, `their` |
| `texts.syntax` | the syntax file of Merismos for the Markdown dialect | the packaged Obsidian syntax |
| `imports.depth` | the levels of imports below a record | 8 |
| `imports.records` | the records of the closure of a record, the record itself included | 64 |
| `imports.bytes` | the bytes of the documents of the records of a closure | 4194304, 4 MiB |

A section `vocabulary` or `typography` replaces the packaged section as a whole. Therefore, a consumer declaring its own vocabulary declares all of it. The section `checks` changes only the checks named in it. In the section `texts`, each reading key left out takes its packaged value. In the section `imports`, each key left out takes its packaged value.

## Imports across repositories

An import naming a record of another repository is read through Anagraphe, as the [formats](formats.md#^across) state. Onomasia opens the repository of the consumer through the read package of Anagraphe, `anagraphe-read`, and takes two values from it:

- the identifier of the consumer, which Anagraphe derives from the section `repository` of its configuration, its remote or its folder, used to normalize the targets of its records;
- the configuration of Anagraphe, named by `texts.anagraphe` when the consumer declares texts, and otherwise the file `anagraphe.yml` at one of the places that [Hodegos](https://github.com/esther-poniatowski/hodegos/blob/main/docs/specification.md) searches: the root, its subfolder `.config/`, or its subfolder `config/`. Two places holding the file stop the run with an error naming both. A configuration kept in another folder, such as `config/tools/`, is read only when `texts.anagraphe` names it. Otherwise, the repository opens with the empty configuration, and its identifier comes from its remote or its folder.

The section `resolution` of that configuration declares the repositories that are not submodules of the root, each with its commit and its remote. Its section `targets.records` names the schema registry of the consumer. The resolver reads the identifier and the contract of each record from the schemas of that registry. A consumer without that registry still reads its sources. Each such import is then reported by the warning `unverified-target`. The section `imports` of `onomasia.yml` sets the limits of each closure. Imported content cannot change them. ^imports

## Outputs

Each output names its product under `product` and its file under `path`, relative to the root. An output also names its notations under `notations`, composed in order, and may name overlays under `overlays`, each overlay changing one of those notations. An output naming an [overlay of a notation of another repository](formats.md#^remote-overlays) is reported as `unresolved-output`, and is not built.

The five products are the following:

| Product | Content |
| --- | --- |
| `macro-table` | the document `onomasia:macro-table@2` |
| `macro-lookup` | the document `onomasia:macro-lookup@2` |
| `latex-package` | a LaTeX package named after its file |
| `mathjax-preamble` | the definitions of the macros, for a preamble plugin of Obsidian |
| `python-expander` | a Python module expanding the macros in mathtext |

The [contracts](contracts.md) specify each product.

The following configuration reads the records of a vault, and writes a package and a lookup. The configuration also leaves the archive of the vault out, and turns one check off:

```yaml
_schema: onomasia:configuration@1
records:
  glossaries: ["**/glossary.yml"]
  notations: ["**/notation.yml"]
  exclude: [archive]
build:
  denotes_targets: [build/gnomon/denotes-targets.yml]
  outputs:
    - {product: latex-package, notations: [mixture], path: build/onomasia/mixture.sty}
    - {product: macro-lookup, notations: [mixture], path: build/onomasia/lookup.yml}
checks:
  undeclared-entry: off
```
