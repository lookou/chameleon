# Related work: reversible masking and encryption

This page compares the approach used here with open-source alternatives (surveyed November 2026). It also lists what is still worth adding.

## Two different problems

| | Reversible masking (pseudonymisation) | Symmetric encryption |
|---|---|---|
| Goal | The AI reads the document but not the identities | Nobody without the key can read the data |
| Output | Readable text with tokens such as `【公司0001】` | Ciphertext |
| Restore | Look up each token in a mapping table | Decrypt with the key |
| Used here for | Text sent to the AI | The mapping table, OCR cache and (via OS disk encryption) the data folder |

This tool needs both. Masking keeps identities away from the AI. Encryption protects the mapping table, which is the one file that can undo the masking.

## Reversible masking: options compared

| Project | How it reverses | Chinese documents | Fit for this tool |
|---|---|---|---|
| [Microsoft Presidio](https://microsoft.github.io/presidio/anonymizer) | Only its `encrypt` operator is reversible (AES with a key). Replace, mask and hash are one-way. | Needs a Chinese NLP model and custom recognisers | Good detection framework. But encrypted spans are long random strings that the AI can't reason about, and there is no review UI. |
| [LangChain `PresidioReversibleAnonymizer`](https://python.langchain.com/docs/guides/privacy/presidio_data_anonymization/reversible) | Keeps a mapping in memory and `deanonymize()`s the answer | Same as Presidio | Same idea as ours; a library, not an auditable workflow |
| [LLM Guard](https://protectai.github.io/llm-guard/input_scanners/anonymize) Anonymize/Deanonymize | Stores originals in a `Vault` | Detection is English-specific | Built for chat pipelines, not document review |
| Small "mask before the prompt, restore in the reply" projects ([veil](https://github.com/antonsoo/veil), [armos-python](https://github.com/armos-ai/armos-python), [maskwire](https://github.com/Guilherme-Ciano/maskwire), [MaskChain](https://github.com/bzdvdn/maskchain), [pii-masker-ai](https://github.com/lui01212/pii-masker-ai)) | Typed placeholders plus a mapping, some with streaming restore | No Chinese recognisers found | Same core idea, aimed at API proxies; no PDF, Word or Excel, layout review, release control or audit trail |
| Format-preserving encryption (FF1) | Encrypts digits or letters into the same format with a key | N/A | Not recommended (below) |

**Conclusion.** No open-source project covers this tool's needs together:
- Chinese company and person detection;
- PDF, Word and Excel input, including scans;
- side-by-side human review and per-file release;
- a send log that is checked again at restore;
- an exportable audit trail.

The closest building blocks are Presidio (detection framework) and the small proxy projects (the same placeholder-and-mapping idea). Replacing our engine with any of them would lose more than it gains.

### Options for people who don't program

The libraries above are Python packages. They need code (or a technical person to set up a gateway) before an auditor can use them. The no-code options seen in surveys are:

- **Browser extensions** that mask chat prompts and restore placeholders in the reply, for example [Rescriber](https://chromewebstore.google.com/detail/rescriber/oglddlncokahjddccgjnnpdlgdbijcbl), [ChatGPT Privacy Shield](https://chromewebstore.google.com/detail/chatgpt-privacy-shield/dphnbciedkeahabnlioegndnnkkejigb) and [PiiBlocker](https://chromewebstore.google.com/detail/piiblocker-%E2%80%94-mask-pii-in/nklghhkmhkmckonncilnaohlihfacoee).
  - They work on typed or pasted chat text only, not on PDF, Word or Excel files.
  - They are tuned for English personal data such as emails and phone numbers.
  - They have no review step and no audit trail.
  - Each one has read access to every page you visit, and their "100% local" claims are vendor statements.
- **Chat front ends or workflow platforms** (Open WebUI, Dify) with a masking plug-in. Someone technical must set up and run the server, and the masking step can't be reviewed by the auditor.
- **Find-and-replace by hand** in Word or WPS. It's reliable for one contract, but error-prone across 20 files a day, and nothing checks for leftovers.

This tool is aimed at the gap these leave: a desktop app an auditor can install and use without help, that works on whole files, shows every replacement for review, and keeps a record suitable for working papers.

### Why numbered placeholders instead of format-preserving encryption

- **The AI understands placeholders.** It can tell that `【公司0001】` is a company. An FPE ciphertext of a name is gibberish, and an FPE'd amount looks like a real but wrong number, which the AI will happily calculate with.
- **Restoring is checkable.** Each token is in the project's table, so the app can flag tokens the AI invented or never received. FPE decrypts any string of the right shape, so invented values decrypt silently to garbage.
- **The standard is in flux.** NIST's [SP 800-38G Rev. 1 draft](https://csrc.nist.gov/pubs/sp/800/38/g/r1/2pd) (February 2025) removes FF3 and FF3-1 after a published attack and keeps only FF1.

## Symmetric encryption: what we use

- **AES-256-GCM** from [pyca/cryptography](https://cryptography.io/), with a random 96-bit nonce per file, the format tag as associated data and authenticated decryption. This is a standard choice; nothing to change.
- **Key derivation:** Argon2id with 64 MiB memory, 3 passes and 4 lanes (RFC 9106's second recommended setting), with a random 16-byte salt per file. The [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) lists Argon2id first, with a minimum of 19 MiB and 2 iterations. An unlock takes about 0.5 s. Where the crypto library has no Argon2id, scrypt N=2^17 (the OWASP scrypt minimum) is used. The algorithm is recorded in each file and covered by the authentication tag.
- **Older files:** earlier development builds used scrypt N=2^15, below the OWASP minimum. Those files are still read, and are rewritten in the new format the first time they are opened with the right password.
- **Add-on integrity:** Ed25519 signatures over a manifest of SHA-256 file hashes.

## What is worth adding

1. ~~Stronger key derivation~~: done in 0.10 (Argon2id, see above).
2. **Optional Chinese NER for unlisted person names (medium).**
   - Today person names are found by word list, labels (法定代表人 and similar) and the "possibly missed" check.
   - An offline model such as [LTP](https://github.com/HIT-SCIR/ltp) or HanLP could suggest extra names.
   - It should go in as suggestions in the "possibly missed" list, never as automatic masking, and as an optional add-on like OCR because of model size.
3. **Detection for English documents (larger).** The interface supports English, but detection rules (company suffixes, ID and phone formats, amounts) are written for Chinese documents. Presidio recognisers could be reused for this.
4. **Not needed:**
   - Deterministic or format-preserving encryption of tokens (reasons above).
   - Encrypting the whole data folder ourselves: OS full-disk encryption (FileVault, BitLocker) already does this better, and the app tells users to use it.
