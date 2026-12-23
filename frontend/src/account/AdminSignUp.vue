<template>
  <CollapsibleSection title="Who can make an account" :open="open" @toggle="open = !open">
    <template #aside><span class="mode-now">{{ nowText }}</span></template>

    <p v-if="state === 'loading'" class="note" role="status">Loading…</p>
    <div v-else-if="state === 'failed'" class="row">
      <p class="problem" role="alert">This could not be loaded.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <div v-else class="sign-up">
      <div class="modes" role="radiogroup" aria-label="Who can make an account">
        <label v-for="choice in MODES" :key="choice.mode" class="check">
          <input type="radio" name="sign-up-mode" :value="choice.mode" :checked="(asking ? 'open' : mode) === choice.mode" :disabled="busy" @change="choose(choice.mode, $event)" />
          <span>{{ choice.title }}<small>{{ choice.text }}</small></span>
        </label>
      </div>
      <div v-if="asking" class="first" role="group" aria-label="A storage limit first">
        <p><strong>First, how much room does each new account get?</strong> Without a limit, one person could fill the disk of this server.</p>
        <AdminStorageLimit id="first" action="Save and let anyone in" :saving="busy" :save="letAnyoneIn">
          Accounts that are here already keep the limit they have.
        </AdminStorageLimit>
      </div>
      <p v-if="error" class="problem" role="alert">{{ error }}</p>

      <template v-if="mode === 'code' && !asking">
        <div v-if="fresh" class="fresh" role="status">
          <p><strong>Copy this code now.</strong> It is not shown again.</p>
          <CopyField :value="fresh.code" label="The new code">
            <button type="button" class="btn btn-secondary" @click="fresh = null">Done</button>
          </CopyField>
        </div>

        <ul v-if="codes.length" class="codes">
          <li v-for="code in codes" :key="code.id">
            <span><strong>{{ code.label || 'Without a name' }}</strong><small>{{ leftOf(code) }}</small></span>
            <button type="button" class="btn btn-secondary btn-sm" :disabled="busy" :aria-label="`Withdraw ${code.label || 'this code'}`" @click="withdraw(code)">Withdraw</button>
          </li>
        </ul>
        <p v-else class="note">There are no codes yet, so nobody can make an account.</p>

        <form class="new-code" @submit.prevent="make">
          <label class="field">Who it is for<input v-model.trim="label" maxlength="64" placeholder="My friends" /></label>
          <label class="field">Accounts it makes<input v-model="uses" type="number" min="1" step="1" placeholder="No limit" /></label>
          <label class="field">Days it works<input v-model="days" type="number" min="1" step="1" placeholder="No limit" /></label>
          <button type="submit" class="btn" :disabled="busy">Make a code</button>
        </form>
      </template>

      <AdminNewAccounts v-if="newAccounts && !asking" :start="newAccounts" :anyone="mode === 'open'" :change="changeNewAccounts" />
    </div>
  </CollapsibleSection>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { CollapsibleSection, CopyField, serverTime } from '../ui'
import AdminNewAccounts from './AdminNewAccounts.vue'
import AdminStorageLimit from './AdminStorageLimit.vue'
import { useAdminSignUp } from './useAdminSignUp.js'

const MODES = [
  { mode: 'off', title: 'Only admins', short: 'Only admins', text: 'You add every account yourself.' },
  { mode: 'code', title: 'People with a code from you', short: 'With a code', text: 'The sign-in page links to a page that asks for the code.' },
  { mode: 'open', title: 'Anyone', short: 'Anyone', text: 'Whoever can open this server can make an account. New accounts need a storage limit for this. You can write terms in Settings.' },
]

const { mode, newAccounts, codes, state, busy, error, fresh, load, setMode, changeNewAccounts, makeCode, withdraw } = useAdminSignUp()

const open = ref(false)
const label = ref('')
const uses = ref('1')
const days = ref('7')
const nowText = computed(() => (state.value === 'ready' ? MODES.find((choice) => choice.mode === mode.value)?.short : ''))

// "Anyone" was chosen, and new accounts have no storage limit yet.
const asking = ref(false)
const unlimited = computed(() => newAccounts.value?.storageLimit === null)

// A server that is open like that already says so without being asked.
watch(state, (now) => { if (now === 'ready' && mode.value === 'open' && unlimited.value) open.value = true })

async function letAnyoneIn({ storageLimit }) {
  if (await setMode('open', storageLimit)) asking.value = false
}

async function choose(next, event) {
  asking.value = next === 'open' && mode.value !== 'open' && unlimited.value
  if (asking.value || next === mode.value) return
  // Refused: the dot goes back to what still holds.
  if (!await setMode(next)) event.target.closest('.modes').querySelector(`[value="${mode.value}"]`).checked = true
}

const numberOrNone = (value) => (value === '' ? null : Number(value))

async function make() {
  if (await makeCode({ label: label.value, uses: numberOrNone(uses.value), days: numberOrNone(days.value) })) label.value = ''
}

function leftOf({ usesLeft, expiresAt }) {
  const until = expiresAt && serverTime(expiresAt)
  if (usesLeft === 0) return 'Used up'
  if (until && until < new Date()) return `Ended on ${until.toLocaleDateString()}`
  const makes = usesLeft == null ? 'Makes any number of accounts' : `Makes ${usesLeft} more account${usesLeft === 1 ? '' : 's'}`
  return until ? `${makes}, until ${until.toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}` : `${makes}, with no end`
}
</script>

<style scoped src="./admin.css"></style>

<style scoped>
.mode-now {
  flex: none;
  color: var(--text-secondary);
  font-size: 0.9rem;
}

.sign-up,
.modes {
  display: grid;
  gap: 0.75rem;
}

.sign-up {
  gap: 1.1rem;
}

.fresh,
.first {
  display: grid;
  gap: 0.6rem;
  padding: 0.9rem 1rem;
  border: 1px solid var(--accent);
  border-radius: 0.5rem;
  background: var(--accent-soft);
}

.fresh :deep(input) {
  font-family: Consolas, 'Courier New', monospace;
}

.codes {
  list-style: none;
}

.codes li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  padding: 0.5rem 0;
}

.codes span {
  min-width: 0;
  overflow-wrap: anywhere;
}

.codes small {
  display: block;
  color: var(--text-secondary);
}

.new-code {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 8.5rem 8.5rem auto;
  align-items: end;
  gap: 0.75rem;
}

.new-code .field {
  font-size: 0.9rem;
}

.new-code input {
  width: 100%;
}

@media (max-width: 700px) {
  .new-code {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .new-code .field:first-child,
  .new-code .btn {
    grid-column: 1 / -1;
  }
}
</style>
