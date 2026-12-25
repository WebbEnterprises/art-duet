# Helpers and keys

The model being taught runs on your CPU. Around it, five helper jobs are done by larger AI models that you
reach with an API key of your own:

| Job | What it does |
|---|---|
| Teacher | Writes the wordings each idea is taught with. |
| Exam writer | Writes exam questions from the idea's meaning only, without seeing the practice questions. |
| Grader | Judges what every answer means, and marks the first wrong word. |
| Reviewer | Checks new questions before they are used. |
| Question checker | Is told which model is being taught, sees only the questions, and judges whether each one is fair for it. |

One key can do all five. With keys from two or three services the jobs can be spread, so that no helper
checks its own work.

## Where keys go

**On the site (the usual way).** Sign in, open `/app`, choose **Keys**, and paste a key:

| Service | Where you get a key | Variable, if you use the environment instead |
|---|---|---|
| Anthropic (Claude) | console.anthropic.com, API keys | `ANTHROPIC_API_KEY` |
| OpenAI | platform.openai.com, API keys | `OPENAI_API_KEY` |
| xAI (Grok) | console.x.ai, API keys | `XAI_API_KEY` |

Then open **Agents**: each key gives you an agent with a name and a model you can change. On the trainer page,
under **Choose agents, chapters and limits**, you pick which agent does which job.

A saved key is encrypted with `ART_SECRET` and written to `keys.enc` in the data folder. The site never shows
it again, to you or to anyone; you can only replace or remove it. Saving keys needs `ART_SECRET` to be set.

**In the environment.** Set one of the three variables above on the server before it starts. It is used when
no key for that service is saved on the site.

**Any other service that speaks the OpenAI chat API** (a local server, a gateway). Per job, set:

```bash
ART_ROLE_LESSON_PROVIDER=openai                       # Teacher
ART_ROLE_LESSON_BASE_URL=https://your-endpoint.example/v1
ART_ROLE_LESSON_MODEL=the-model-name
ART_ROLE_LESSON_API_KEY=PUT-THE-KEY-HERE
```

The job names are `LESSON` (Teacher), `SEALED` (Exam writer), `GRADER` (Grader) and `OVERSEER` (Reviewer and
Question checker). These settings count only while no key and no Agents page have been saved on the site.

## What it costs

Every helper call is counted on the trainer page under **Admin**, by kind. There is no limit unless you set
one there. A short lesson on one chapter makes a few dozen calls. What a call costs is set by the service whose
key you use.

## Keeping keys safe

- Nothing in this package holds a key. `env.example` has placeholders only.
- Don't put a filled-in `.env`, `keys.enc` or `agents.json` in a public repository or a shared zip.
- If a key may have leaked, revoke it at the service that issued it, then save the new one on the Keys page.
- The watch page never shows a key, an agent's name or a helper's raw reply.
