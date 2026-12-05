const VALID_SPEAKERS = new Set(['customer', 'agent'])
const DEFAULT_START_TIMESTAMP = 1.0
const DEFAULT_STEP_SECONDS = 3.0

// Matches optional leading timestamp: [12.5s] or [12.5] or [00:12]
const LEADING_TS_RE = /^\[(\d+(?::\d{1,2})?(?:\.\d+)?)\s*s?\]\s*(.+)$/i
// Matches "Speaker (12.5s): text" or "Speaker [12.5s]: text" or "Speaker: text"
const SPEAKER_LINE_RE =
  /^([A-Za-z0-9_-]+)(?:\s*[\[(]\s*(-?\d+(?::\d{1,2})?(?:\.\d+)?)\s*s?\s*[\])])?\s*:\s*(.*)$/

function parseTimestampToken(rawToken) {
  if (rawToken === undefined || rawToken === null || rawToken === '') {
    return { valid: true, value: null }
  }
  const trimmed = String(rawToken).trim()
  if (trimmed.includes(':')) {
    const parts = trimmed.split(':')
    if (parts.length !== 2) {
      return { valid: false, value: null }
    }
    const mins = Number(parts[0])
    const secs = Number(parts[1])
    if (!Number.isFinite(mins) || !Number.isFinite(secs) || mins < 0 || secs < 0 || secs >= 60) {
      return { valid: false, value: null }
    }
    return { valid: true, value: Number((mins * 60 + secs).toFixed(2)) }
  }
  const num = Number(trimmed)
  if (!Number.isFinite(num) || num < 0) {
    return { valid: false, value: null }
  }
  return { valid: true, value: Number(num.toFixed(2)) }
}

/**
 * Parse a raw pasted multi-line conversation transcript into validated turns.
 *
 * Recognized formats:
 *   Customer: Hello.
 *   Agent: How can I help you?
 *   [4.5s] Agent: Your EMI is due on the 5th.
 *   Customer (10s): Thank you.
 *
 * Assigns sequential timestamps (1.0, 4.0, 7.0, ...) when omitted.
 */
export function parseRawTranscript(rawText) {
  if (typeof rawText !== 'string' || !rawText.trim()) {
    return {
      turns: [],
      errors: [{ line: 1, raw: '', message: 'Transcript text cannot be empty.' }],
    }
  }

  const lines = rawText.split(/\r?\n/)
  const turns = []
  const errors = []
  let nextDefaultTs = DEFAULT_START_TIMESTAMP

  lines.forEach((rawLine, index) => {
    const lineNumber = index + 1
    const line = rawLine.trim()
    if (!line) {
      return
    }

    let working = line
    let leadingTs = null
    const leadingMatch = working.match(LEADING_TS_RE)
    if (leadingMatch) {
      const parsedLeading = parseTimestampToken(leadingMatch[1])
      if (!parsedLeading.valid) {
        errors.push({
          line: lineNumber,
          raw: line,
          message: `Line ${lineNumber}: Invalid timestamp '${leadingMatch[1]}'.`,
        })
        return
      }
      leadingTs = parsedLeading.value
      working = leadingMatch[2].trim()
    }

    const match = working.match(SPEAKER_LINE_RE)
    if (!match) {
      errors.push({
        line: lineNumber,
        raw: line,
        message: `Line ${lineNumber}: Unrecognized format. Start each message with "Customer:" or "Agent:".`,
      })
      return
    }

    const rawSpeaker = match[1].trim().toLowerCase()
    const inlineTsRaw = match[2]
    const messageText = match[3].trim()

    if (!VALID_SPEAKERS.has(rawSpeaker)) {
      errors.push({
        line: lineNumber,
        raw: line,
        message: `Line ${lineNumber}: Invalid speaker label "${match[1]}". Expected "Customer" or "Agent".`,
      })
      return
    }

    if (!messageText) {
      errors.push({
        line: lineNumber,
        raw: line,
        message: `Line ${lineNumber}: Message text for "${rawSpeaker}" cannot be empty.`,
      })
      return
    }

    let timestamp = leadingTs
    if (inlineTsRaw !== undefined) {
      const parsedInline = parseTimestampToken(inlineTsRaw)
      if (!parsedInline.valid) {
        errors.push({
          line: lineNumber,
          raw: line,
          message: `Line ${lineNumber}: Timestamp must be a non-negative number (got "${inlineTsRaw}").`,
        })
        return
      }
      timestamp = parsedInline.value
    }

    if (timestamp === null) {
      timestamp = Number(nextDefaultTs.toFixed(2))
    }
    nextDefaultTs = timestamp + DEFAULT_STEP_SECONDS

    turns.push({
      speaker: rawSpeaker,
      text: messageText,
      timestamp: String(timestamp),
    })
  })

  if (turns.length === 0 && errors.length === 0) {
    errors.push({
      line: 1,
      raw: '',
      message: 'Transcript must contain at least one customer or agent message.',
    })
  }

  return { turns, errors }
}

/**
 * Format structured turns back into readable pasted transcript text.
 */
export function formatTurnsToTranscript(turns) {
  if (!Array.isArray(turns) || turns.length === 0) return ''
  return turns
    .filter((t) => t && String(t.text || '').trim())
    .map((t) => {
      const role = t.speaker === 'agent' ? 'Agent' : 'Customer'
      const ts = t.timestamp !== '' && t.timestamp !== null && t.timestamp !== undefined
        ? ` [${t.timestamp}s]`
        : ''
      return `${role}${ts}: ${String(t.text).trim()}`
    })
    .join('\n')
}

/**
 * Normalize turns from either input mode into the CallAuditRequest transcript payload.
 */
export function buildAuditTranscriptPayload(turns) {
  if (!Array.isArray(turns) || turns.length === 0) {
    return {
      valid: false,
      error: 'At least one conversation turn is required.',
      transcript: [],
    }
  }

  const normalized = []
  for (let i = 0; i < turns.length; i += 1) {
    const turn = turns[i]
    const speaker = String(turn?.speaker || '').trim().toLowerCase()
    const text = String(turn?.text || '').trim()
    if (!VALID_SPEAKERS.has(speaker)) {
      return {
        valid: false,
        error: `Turn ${i + 1}: Invalid speaker "${turn?.speaker}". Must be customer or agent.`,
        transcript: [],
      }
    }
    if (!text) {
      return {
        valid: false,
        error: `Turn ${i + 1}: Message text cannot be empty.`,
        transcript: [],
      }
    }

    let timestamp = null
    if (turn.timestamp !== '' && turn.timestamp !== null && turn.timestamp !== undefined) {
      const num = Number(turn.timestamp)
      if (!Number.isFinite(num) || num < 0) {
        return {
          valid: false,
          error: `Turn ${i + 1}: Timestamp must be a non-negative number.`,
          transcript: [],
        }
      }
      timestamp = num
    }

    normalized.push({ speaker, text, timestamp })
  }

  return { valid: true, error: null, transcript: normalized }
}
