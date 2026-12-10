/** A project as the dashboard's pages use it (mapped from the API's by the projects store). */
export interface Project {
  id: number
  name: string
  description: string
  project_type: 'house' | 'building' | 'dog_house' | 'garage' | 'addition'
  location: string
  address: string
  lot_size: number
  climate_zone: string
  total_square_footage: number
  number_of_floors: number
  building_height: number
  target_budget: number
  target_completion_days: number
  status: 'draft' | 'planning' | 'in_progress' | 'completed' | 'on_hold'
  progress_percentage: number
  created_at: string
  updated_at: string
  started_at?: string
  completed_at?: string
  metadata?: Record<string, any>
}

/** The signed-in user. */
export interface User {
  id: number
  username: string
  email: string
  first_name: string
  last_name: string
  role: 'admin' | 'manager' | 'worker' | 'client'
  permissions: string[]
  is_active: boolean
  last_login?: string
  created_at: string
  updated_at: string
}

/** What /auth/login returns besides the user. */
export interface AuthTokens {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
}
