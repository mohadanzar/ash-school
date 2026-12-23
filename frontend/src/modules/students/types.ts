export interface CurrentEnrollment { enrollment_id: string; roll_number: number | null; status: string; section_id: string; section: string; grade_id: number; grade: string }
export interface Guardian {
  id: string; first_name: string; last_name: string; phone: string; alternate_phone: string | null; email: string | null; has_login: boolean;
  occupation?: string | null; address?: string | null; annual_income?: number | null;
  relationship: string; is_primary: boolean; is_emergency_contact: boolean; can_pickup: boolean; has_fee_responsibility: boolean;
}
export interface StudentFull {
  id: string; admission_number: string; first_name: string; middle_name: string | null; last_name: string; gender: string; date_of_birth: string;
  admission_date: string; status: string; photo_url: string | null; blood_group: string | null; religion: string | null; community: string | null;
  nationality: string | null; mother_tongue: string | null; aadhaar_masked: string | null; address_line1: string | null; address_line2: string | null;
  city: string | null; state: string | null; postal_code: string | null; medical_conditions: string | null; allergies: string | null;
  special_needs: string | null; emergency_contact_name: string | null; emergency_contact_phone: string | null; transport_required: boolean;
  current_enrollment: CurrentEnrollment | null; guardians: Guardian[];
}
