<template>
  <FormWrapper class="max-w-xl mx-auto">
    <DsfrInputGroup :error-message="firstErrorMsg(v$, 'identifier')">
      <!-- add a hint with the SIREN? -->
      <DsfrInput
        :label="`Numéro de ${identifierType.toUpperCase()}`"
        :hint="
          identifierType.toUpperCase() !== 'SIRET'
            ? 'Merci d\'utiliser des majuscules'
            : `Il faut que le SIRET commence avec le même SIREN : ${siren}`
        "
        v-model="identifier"
        required
        labelVisible
        @input="removeSpaces"
      />
      <div v-if="identifierType == 'siret'" class="mt-2">
        <ExternalLink href="https://annuaire-entreprises.data.gouv.fr/" text="Annuaire des entreprises" />
      </div>
    </DsfrInputGroup>
    <div class="flex gap-x-2 mt-8">
      <DsfrButton @click="$emit('editCancelled')" secondary>
        Annuler
        <span class="fr-sr-only">la modification du SIRET</span>
      </DsfrButton>
      <DsfrButton icon="ri-arrow-right-line" iconRight @click="submitIdentifier" :disabled="isFetching">
        Vérifier et sauvegarder
        <span class="fr-sr-only">le SIRET</span>
      </DsfrButton>
    </div>
  </FormWrapper>
</template>

<script setup>
import { ref, onMounted, computed } from "vue"
import { useVuelidate } from "@vuelidate/core"
import { errorSiren, firstErrorMsg, removeSpaces } from "@/utils/forms"
import FormWrapper from "@/components/FormWrapper"
import ExternalLink from "@/components/ExternalLink"

const identifier = ref("")
const isFetching = ref(false) // To be replaced by the var controlled by the fetch

const props = defineProps({ company: Object })
const emit = defineEmits(["responseReady", "editCancelled"])

const initialIdentifier = computed(() => props.company.siret || props.company.tva)
const siren = computed(() => props.company.siret?.slice(0, 9))
const rules = computed(() => {
  return {
    identifier: errorSiren(initialIdentifier.value),
  }
})
const $externalResults = ref({})
const v$ = useVuelidate(rules, { identifier }, { $externalResults })

const identifierType = computed(() => {
  return props.company.siret ? "siret" : "tva"
})

const submitIdentifier = async () => {
  v$.value.$clearExternalResults()
  v$.value.$validate()
  if (v$.value.$error) {
    return
  }

  // TODO
}

onMounted(async () => {
  identifier.value = initialIdentifier.value
})
</script>
