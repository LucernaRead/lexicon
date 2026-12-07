# Formats

## SQLite (`lexicon-SRC-TGT.sqlite.zst`)

The full data of one direction. Decompress with `zstd -d`.

| Table | One row per | Main columns |
|---|---|---|
| `lexeme` | headword (lemma + part of speech + homograph) | `lemma`, `lemma_key` (normalized lookup key), `entry` (dictionary form when it differs, e.g. `se lever`), `upos` (Universal Dependencies part of speech), `gender`, `pronunciation` (JSON: `ipa`, `kana`, `pinyin`) |
| `form` | inflected or variant form of a lexeme | `lexeme_id`, `form`, `form_key`, `feats` (UD features such as `Case=Nom\|Number=Plur`) |
| `sense` | source-language sense of a lexeme | `lexeme_id`, `ord`, `definition`, `register_tags` |
| `gloss` | group of translation words | `lexeme_id` (NULL when the source could not tell which homograph), `sense_id` (NULL when not aligned to one sense), `lang`, `lemma_key`, `target`, `words` (JSON array), `definition` (target-language definition), `origin` (`dict`, `machine` or `llm`), `source_id` |
| `source` | data source | `id`, `name`, `license`, `attribution`, `url` |
| `grade` | source-language word | `lang`, `lemma_key`, `score` (learner difficulty 0–5, higher is harder), `source` (`human`: mean of three annotators; `model`: grading model) |

`sense.register_tags` holds register labels such as `colloquial`, `obsolete`, `slang` or `literary`.

To look up a typed word: normalize it, find lexemes whose `lemma_key` equals it or that have a `form` whose
`form_key` equals it, then read their glosses (`gloss.lexeme_id`) and the lemma-level glosses
(`gloss.lexeme_id IS NULL AND gloss.lemma_key = lexeme.lemma_key`).

## Derived formats

[tools/export_formats.py](../tools/export_formats.py) writes these from the SQLite file. An entry is a lexeme with
translations; lemma-level glosses form an entry without a part of speech. Inflected forms point to their headword.

- **JSON Lines** (`.jsonl.gz`): one line per headword:
  `{"headword", "entries": [{"pos", "gender", "pronunciation", "difficulty": {"score", "source"}, "senses": [{"translations", "definition", "source"}]}], "forms"}`.
- **StarDict** (`.stardict.zip`): StarDict 3.0.0 `.ifo`, `.idx`, `.dict` (HTML articles, `sametypesequence=h`) and
  `.syn` (inflected forms).
- **Yomitan** (`.yomitan.zip`): format 3 term banks. Inflected forms are term entries whose glossary points to the
  headword.
- **TEI** (`.tei.xml.gz`): TEI P5 `<entry>` elements with `<form type="lemma">`, `<form type="inflected">`,
  `<gramGrp>` and `<sense>` holding `<cit type="trans">` translations.
