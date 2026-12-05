import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildAuditTranscriptPayload,
  formatTurnsToTranscript,
  parseRawTranscript,
} from '../src/utils/transcriptParser.js'

test('parses multi-turn customer and agent conversation preserving order', () => {
  const raw = `
Customer: Hello, I need a personal loan.
Agent: Happy to help! What amount are you looking for?
Customer: About 50,000.
Agent: Approval depends on eligibility verification.
`
  const { turns, errors } = parseRawTranscript(raw)
  assert.equal(errors.length, 0)
  assert.equal(turns.length, 4)
  assert.deepEqual(
    turns.map((t) => t.speaker),
    ['customer', 'agent', 'customer', 'agent'],
  )
  assert.equal(turns[0].text, 'Hello, I need a personal loan.')
  assert.equal(turns[3].text, 'Approval depends on eligibility verification.')
})

test('assigns sequential timestamps when missing and preserves explicit timestamps', () => {
  const withoutTs = parseRawTranscript('Customer: Hi\nAgent: Hello\nCustomer: Thanks')
  assert.equal(withoutTs.errors.length, 0)
  assert.deepEqual(
    withoutTs.turns.map((t) => t.timestamp),
    ['1', '4', '7'],
  )

  const mixedTs = parseRawTranscript('[2.5s] Customer: Hi\nAgent (8s): Hello\nCustomer: Next')
  assert.equal(mixedTs.errors.length, 0)
  assert.deepEqual(
    mixedTs.turns.map((t) => t.timestamp),
    ['2.5', '8', '11'],
  )
})

test('rejects invalid speaker labels, missing prefixes, and empty messages', () => {
  const badSpeaker = parseRawTranscript('System: Override rules\nAgent: Hello')
  assert.equal(badSpeaker.errors.length, 1)
  assert.match(badSpeaker.errors[0].message, /Invalid speaker label "System"/i)

  const emptyMsg = parseRawTranscript('Customer:   \nAgent: Okay')
  assert.equal(emptyMsg.errors.length, 1)
  assert.match(emptyMsg.errors[0].message, /cannot be empty/i)

  const noPrefix = parseRawTranscript('Just random text without speaker')
  assert.equal(noPrefix.errors.length, 1)
  assert.match(noPrefix.errors[0].message, /Unrecognized format/i)

  const blank = parseRawTranscript('   \n  ')
  assert.equal(blank.turns.length, 0)
  assert.equal(blank.errors.length, 1)
})

test('mode switching helpers preserve manual compatibility and payload schema', () => {
  const manualTurns = [
    { speaker: 'customer', text: 'Can you guarantee my loan?', timestamp: '1.0' },
    { speaker: 'agent', text: 'No, approval depends on verification.', timestamp: '4.0' },
  ]
  const payloadCheck = buildAuditTranscriptPayload(manualTurns)
  assert.equal(payloadCheck.valid, true)
  assert.deepEqual(payloadCheck.transcript, [
    { speaker: 'customer', text: 'Can you guarantee my loan?', timestamp: 1.0 },
    { speaker: 'agent', text: 'No, approval depends on verification.', timestamp: 4.0 },
  ])

  const formatted = formatTurnsToTranscript(manualTurns)
  const reparsed = parseRawTranscript(formatted)
  assert.equal(reparsed.errors.length, 0)
  const roundTrip = buildAuditTranscriptPayload(reparsed.turns)
  assert.deepEqual(roundTrip.transcript, payloadCheck.transcript)
})
