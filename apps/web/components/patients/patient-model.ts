export type PatientFields = {
  name_parts: string[];
  phone_raw: string | null;
  date_of_birth: string | null;
  declared_age: string | null;
  age_reference_date: string | null;
  preliminary_medical_history: string | null;
  chronic_illnesses: string | null;
  drug_allergies: string | null;
  food_allergies: string | null;
  prior_examination_notes: string | null;
  preliminary_test_information: string | null;
};

export type ReadPatient = PatientFields & {
  id: string;
  phone_normalized: string | null;
  archived: boolean;
  demographic_revision: number;
  lifecycle_revision: number;
};

export type PatientPage = {
  items: ReadPatient[];
  next_cursor: string | null;
};
