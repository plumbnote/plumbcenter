# Providers and keys

PlumbCenter keeps one set of AI provider settings for all the Plumb apps. Enter a key once; each
app that uses AI reads it from the OS credential store itself.

Providers: OpenAI (`openai`), Anthropic (`anthropic`), Google Gemini (`gemini`), OpenRouter
(`openrouter`), Groq (`groq`), Z.ai (`zai`), Ollama (`ollama`, local, no key) and Kilo (`kilo`).

## List them

```sh
plumbcenter providers list
plumbcenter providers list --json
```

Keys are never printed; the `key` column says `saved`, `no` or `n/a`.

## Save a key

```sh
plumbcenter providers set-key anthropic
```

At a terminal you get a hidden prompt. In a script, pipe the key in on stdin:

```sh
printf '%s\n' "$ANTHROPIC_API_KEY" | plumbcenter providers set-key anthropic
```

A key is never accepted as a command-line argument (it would end up in shell history and process
lists). Saving a key also enables the provider.

In the desktop hub: Providers page, paste the key into the card, Save, then Test connection.

## Where keys are stored

- The OS credential store through `keyring`: service `plumbnote`, account = the provider id
  (Windows Credential Manager, macOS Keychain, Secret Service on Linux).
- On Windows without a usable keyring: a per-user DPAPI-encrypted file, `secrets/<id>.bin` under
  `~/.plumbnote`.
- On Linux with no keyring, `set-key` refuses. Install and unlock gnome-keyring or KWallet.

Keys are never written to `providers.json`, logs, diagnostics bundles or the screen, and PlumbCenter
does not pass them to the apps it starts.

## A default provider per app

```sh
plumbcenter providers set-default plumbdoctor anthropic
plumbcenter providers set-default plumbdoctor none      # clear it
```

Saved in `~/.plumbnote/providers.json`. Which apps read it is listed in the README ("Works with").

## Health

```sh
plumbcenter providers health            # ping each enabled provider, save a redacted snapshot
plumbcenter providers health --history 5  # the last 5 snapshots, no network
plumbcenter providers health --no-record  # ping without saving
```

Exit 1 when an enabled provider is down. Pings are cheap `GET` requests to each provider's documented
endpoint with your key; no tokens are spent on a model.
