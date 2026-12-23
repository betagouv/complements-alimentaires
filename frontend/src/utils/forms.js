import { helpers, required, email, numeric, integer, maxLength } from "@vuelidate/validators"

/* Using vuelidate validation, return the first error message, or "" if no error found. */
export const firstErrorMsg = (v, fieldName) => (v[fieldName]?.$error ? v[fieldName].$errors[0].$message : null)

// reusable field errors
const REQUIRED = helpers.withMessage("Ce champ doit être rempli", required)
export const errorRequiredField = { required: REQUIRED }
export const errorRequiredEmail = {
  required: REQUIRED,
  email: helpers.withMessage("L'e-mail doit être en format valide (ex : nom@example.com)", email),
}
export const errorNumeric = {
  numeric: helpers.withMessage("Ce champ doit être un chiffre", numeric),
}
export const errorInteger = {
  integer: helpers.withMessage("Ce champ doit être un chiffre entier", integer),
}
export const errorMaxStringLength = (max) => {
  return {
    maxLength: helpers.withMessage(
      ({ $params, $model }) => `Ce champ ne doit pas dépasser ${$params.max} caractères, ${$model.length} actuel`,
      maxLength(max)
    ),
  }
}
export const errorRequiredPhoneNumber = {
  required: REQUIRED,
  ...errorMaxStringLength(16), // le format E164 demande un + et un max de 15 chiffres
  phoneNumber: helpers.withMessage("Le numéro doit être en format valide (ex : +33612345678)", (phoneNumber) =>
    /^\+[1-9]\d{1,14}$/.test(phoneNumber)
  ),
}

export const getAllIndexesOfRegex = (array, regex) => {
  return array.map((obj) => (regex.test(obj.name) ? obj.id : -1)).filter((i) => i != -1)
}

// met les choix "Autre % (à préciser)" en dernier dans la liste
export const pushOtherChoiceFieldAtTheEnd = (choices) => {
  const otherObjsIds = getAllIndexesOfRegex(choices, /Autre.*(à préciser)/)
  if (otherObjsIds) {
    const otherObjs = choices.filter((obj) => otherObjsIds.includes(obj.id))
    choices = choices.filter((obj) => !otherObjsIds.includes(obj.id))
    choices.push(...otherObjs)
  }
  return choices
}

export const toOptions = (list) => {
  const options =
    (list || [])
      .map((x) => ({ value: x.id, text: x.name.split(" (à préciser)")[0] })) // Transforme la réponse API en options pour les champs select
      .sort((a, b) => a.text.localeCompare(b.text)) || [] // Triage alphabétique
  options.unshift({ disabled: true, text: "---------" })
  options.unshift({ value: "", text: "Tout afficher" })
  return options
}

// Outil pour permettre un copier coller sans erreur d'un numéro d'identification
export const removeSpaces = (event) => (event.target.value = event.target.value.replace(/\s/g, ""))

const startsWith = (initialSiret) => (value) => value.startsWith(initialSiret.slice(0, 9))

export const errorSiren = (initialSiret) => {
  return {
    required: REQUIRED,
    // TODO: consider adding params to show the SIREN again
    identifier: helpers.withMessage(({ $params, $model }) => "Le SIREN doit être le même", startsWith(initialSiret)),
  }
}
