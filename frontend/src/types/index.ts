export type UserRole =
  | 'platform_admin'
  | 'restaurant_owner'
  | 'restaurant_manager'
  | 'waiter'
  | 'kitchen_staff'
  | 'cashier'
  | 'customer_feedback';

export interface User {
  id: string;
  username: string;
  email: string;
  full_name: string;
  role: UserRole;
  restaurant_id?: string | null;
  outlet_id?: string | null;
  preferred_language: string;
  phone: string;
  is_active: boolean;
  is_demo_user: boolean;
}

export interface TableInfo {
  id: string;
  outlet_id: string;
  table_number: string;
  section_name: string;
  capacity: number;
  status: string;
  assigned_waiter_id?: string | null;
  assigned_waiter_name?: string | null;
  active_session?: {
    id: string;
    customer_count: number;
    consent_status: string;
    started_at: string;
    feedback_token: string;
    active_order_count: number;
    current_bill_paise: number;
    bill_id?: string | null;
    bill_version?: number | null;
    bill_status?: string | null;
    bill_is_stale?: boolean;
    bill_remaining_paise?: number;
  } | null;
}

export interface MenuItem {
  id: string;
  item_code: string;
  name: string;
  category_id: string;
  category: string;
  description: string;
  price_paise: number;
  prep_time_minutes: number;
  is_veg: boolean;
  available: boolean;
  is_active: boolean;
  image_url?: string | null;
  ingredients: string[];
  allergens: string[];
  multilingual_names: Record<string, string>;
  aliases: string[];
  variants: { id: string; name: string; price_delta_paise: number }[];
  allowed_customizations: string[];
}

export interface OrderItem {
  id?: string;
  menu_item_id: string;
  item_code: string;
  item_name: string;
  variant_name?: string | null;
  quantity: number;
  unit_price_paise: number;
  line_total_paise: number;
  original_line_total_paise?: number;
  customizations: string[];
  notes?: string;
  prep_status?: string;
  is_billable?: boolean;
}

export interface Order {
  id: string;
  order_number: string;
  ticket_number: string;
  session_id: string;
  table_id: string;
  table_number: string;
  waiter_id: string;
  waiter_name: string;
  round_number: number;
  status: string;
  priority: string;
  is_delayed: boolean;
  special_instructions: string;
  kitchen_notes: string;
  subtotal_paise: number;
  original_transcript?: string | null;
  was_corrected: boolean;
  created_at: string;
  accepted_at?: string | null;
  preparing_at?: string | null;
  ready_at?: string | null;
  served_at?: string | null;
  ready_items_count?: number;
  active_items_count?: number;
  unavailable_items_count?: number;
  cancelled_items_count?: number;
  items: OrderItem[];
}

export interface WearableDevice {
  id: string;
  device_code: string;
  name: string;
  hardware_type: string;
  firmware_version: string;
  pairing_code: string;
  connection_status: string;
  led_state: string;
  battery_percent: number;
  is_charging: boolean;
  is_active: boolean;
  is_maintenance: boolean;
  last_heartbeat_at?: string | null;
  last_vibration?: string | null;
  last_notification?: string | null;
  assigned_waiter_id?: string | null;
  assigned_waiter_name?: string | null;
}

export interface Bill {
  id: string;
  bill_number: string;
  session_id: string;
  session_status?: string;
  table_id: string;
  table_number: string;
  version: number;
  is_stale: boolean;
  stale_reason?: string;
  subtotal_paise: number;
  cgst_paise: number;
  sgst_paise: number;
  service_charge_paise: number;
  discount_paise: number;
  adjustment_paise: number;
  total_paise: number;
  paid_paise: number;
  remaining_paise: number;
  status: string;
  split_count: number;
  created_at: string;
  paid_at?: string | null;
  items: {
    id: string;
    item_name: string;
    quantity: number;
    unit_price_paise: number;
    line_total_paise: number;
    customizations: string[];
  }[];
  payments: {
    id: string;
    payment_reference: string;
    method: string;
    amount_paise: number;
    status: string;
    bill_version?: number;
    provider: string;
    is_simulated: boolean;
    created_at: string;
    verified_at?: string | null;
  }[];
}

export function formatINR(paise: number): string {
  const rupees = (paise || 0) / 100;
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: paise % 100 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(rupees);
}
