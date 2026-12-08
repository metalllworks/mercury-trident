
export type Json = string | number | boolean | null | { [key: string]: Json | undefined } | Json[]

export type Database = {
  
  "graphql_public": {
          Tables: {
            [_ in never]: never
          }
          Views: {
            [_ in never]: never
          }
          Functions: {
            "graphql":
{ Args: { "extensions"?: Json,"operationName"?: string,"query"?: string,"variables"?: Json }; Returns: Json
                           }
          }
          Enums: {
            [_ in never]: never
          }
          CompositeTypes: {
            [_ in never]: never
          }
        },"public": {
          Tables: {
            "ce_app_config": {
                  Row: {
                    "key": string,"value": string
                  }
                  ComputedFields: never
                  Insert: {
                    "key": string,"value": string
                  }
                  Update: {
                    "key"?: string,"value"?: string
                  }
                  Relationships: [
                    
                  ]
                },"ce_assignments": {
                  Row: {
                    "category_id": string | null,"class_id": string,"created_at": string,"created_by": string,"due_at": string | null,"id": string,"instructions": string,"is_graded": boolean,"live_session_id": string | null,"max_attempts": number | null,"mode": string,"open_at": string | null,"play_type": string,"points_possible": number,"set_id": string | null,"settings": NonNullable<Json>,"status": string,"title": string,"updated_at": string,"is_assignment_open": boolean | null
                  }
                  ComputedFields: "is_assignment_open"
                  Insert: {
                    "category_id"?: string | null,"class_id": string,"created_at"?: string,"created_by": string,"due_at"?: string | null,"id"?: string,"instructions"?: string,"is_graded"?: boolean,"live_session_id"?: string | null,"max_attempts"?: number | null,"mode": string,"open_at"?: string | null,"play_type": string,"points_possible"?: number,"set_id"?: string | null,"settings"?: NonNullable<Json>,"status"?: string,"title": string,"updated_at"?: string
                  }
                  Update: {
                    "category_id"?: string | null,"class_id"?: string,"created_at"?: string,"created_by"?: string,"due_at"?: string | null,"id"?: string,"instructions"?: string,"is_graded"?: boolean,"live_session_id"?: string | null,"max_attempts"?: number | null,"mode"?: string,"open_at"?: string | null,"play_type"?: string,"points_possible"?: number,"set_id"?: string | null,"settings"?: NonNullable<Json>,"status"?: string,"title"?: string,"updated_at"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "assignments_category_id_fkey"
      columns: ["category_id"]
isOneToOne: false
      referencedRelation: "ce_grade_categories"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "assignments_class_id_fkey"
      columns: ["class_id"]
isOneToOne: false
      referencedRelation: "ce_classes"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "assignments_created_by_fkey"
      columns: ["created_by"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "assignments_live_session_fk"
      columns: ["live_session_id"]
isOneToOne: false
      referencedRelation: "ce_live_sessions"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "assignments_set_id_fkey"
      columns: ["set_id"]
isOneToOne: false
      referencedRelation: "ce_question_sets"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_attempt_answers": {
                  Row: {
                    "answered_at": string,"attempt_id": string,"id": number,"is_correct": boolean,"is_first": boolean,"question_id": string,"response": NonNullable<Json>
                  }
                  ComputedFields: never
                  Insert: {
                    "answered_at"?: string,"attempt_id": string,"id"?: never,"is_correct": boolean,"is_first": boolean,"question_id": string,"response": NonNullable<Json>
                  }
                  Update: {
                    "answered_at"?: string,"attempt_id"?: string,"id"?: never,"is_correct"?: boolean,"is_first"?: boolean,"question_id"?: string,"response"?: NonNullable<Json>
                  }
                  Relationships: [
                    {
      foreignKeyName: "attempt_answers_attempt_id_fkey"
      columns: ["attempt_id"]
isOneToOne: false
      referencedRelation: "ce_attempts"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "attempt_answers_question_id_fkey"
      columns: ["question_id"]
isOneToOne: false
      referencedRelation: "ce_questions"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_attempts": {
                  Row: {
                    "answered_count": number,"assignment_id": string,"coins_awarded": number,"correct_count": number,"credits": number,"game_score": number,"id": string,"is_late": boolean,"last_answer_at": string | null,"percent": number | null,"question_order": (string)[],"started_at": string,"status": string,"submitted_at": string | null,"team_id": string | null,"total_answers": number,"total_correct": number,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "answered_count"?: number,"assignment_id": string,"coins_awarded"?: number,"correct_count"?: number,"credits"?: number,"game_score"?: number,"id"?: string,"is_late"?: boolean,"last_answer_at"?: string | null,"percent"?: number | null,"question_order"?: (string)[],"started_at"?: string,"status"?: string,"submitted_at"?: string | null,"team_id"?: string | null,"total_answers"?: number,"total_correct"?: number,"user_id": string
                  }
                  Update: {
                    "answered_count"?: number,"assignment_id"?: string,"coins_awarded"?: number,"correct_count"?: number,"credits"?: number,"game_score"?: number,"id"?: string,"is_late"?: boolean,"last_answer_at"?: string | null,"percent"?: number | null,"question_order"?: (string)[],"started_at"?: string,"status"?: string,"submitted_at"?: string | null,"team_id"?: string | null,"total_answers"?: number,"total_correct"?: number,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "attempts_assignment_id_fkey"
      columns: ["assignment_id"]
isOneToOne: false
      referencedRelation: "ce_assignments"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "attempts_team_id_fkey"
      columns: ["team_id"]
isOneToOne: false
      referencedRelation: "ce_teams"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "attempts_user_id_fkey"
      columns: ["user_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_blocked_words": {
                  Row: {
                    "word": string
                  }
                  ComputedFields: never
                  Insert: {
                    "word": string
                  }
                  Update: {
                    "word"?: string
                  }
                  Relationships: [
                    
                  ]
                },"ce_chat_messages": {
                  Row: {
                    "author_id": string,"body": string,"class_id": string,"created_at": string,"deleted_at": string | null,"deleted_by": string | null,"id": string,"was_filtered": boolean
                  }
                  ComputedFields: never
                  Insert: {
                    "author_id": string,"body": string,"class_id": string,"created_at"?: string,"deleted_at"?: string | null,"deleted_by"?: string | null,"id"?: string,"was_filtered"?: boolean
                  }
                  Update: {
                    "author_id"?: string,"body"?: string,"class_id"?: string,"created_at"?: string,"deleted_at"?: string | null,"deleted_by"?: string | null,"id"?: string,"was_filtered"?: boolean
                  }
                  Relationships: [
                    {
      foreignKeyName: "chat_messages_author_id_fkey"
      columns: ["author_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "chat_messages_class_id_fkey"
      columns: ["class_id"]
isOneToOne: false
      referencedRelation: "ce_classes"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "chat_messages_deleted_by_fkey"
      columns: ["deleted_by"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_class_members": {
                  Row: {
                    "class_id": string,"joined_at": string,"muted_until": string | null,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "class_id": string,"joined_at"?: string,"muted_until"?: string | null,"user_id": string
                  }
                  Update: {
                    "class_id"?: string,"joined_at"?: string,"muted_until"?: string | null,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "class_members_class_id_fkey"
      columns: ["class_id"]
isOneToOne: false
      referencedRelation: "ce_classes"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "class_members_user_id_fkey"
      columns: ["user_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_class_visits": {
                  Row: {
                    "class_id": string,"user_id": string,"visited_at": string
                  }
                  ComputedFields: never
                  Insert: {
                    "class_id": string,"user_id": string,"visited_at"?: string
                  }
                  Update: {
                    "class_id"?: string,"user_id"?: string,"visited_at"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "class_visits_class_id_fkey"
      columns: ["class_id"]
isOneToOne: false
      referencedRelation: "ce_classes"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "class_visits_user_id_fkey"
      columns: ["user_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_classes": {
                  Row: {
                    "archived_at": string | null,"banned_words": (string)[],"banner_url": string | null,"chat_enabled": boolean,"code": string,"color": string,"created_at": string,"id": string,"is_weighted": boolean,"name": string,"period": string,"students_can_post": boolean,"teacher_id": string,"theme": string,"updated_at": string
                  }
                  ComputedFields: never
                  Insert: {
                    "archived_at"?: string | null,"banned_words"?: (string)[],"banner_url"?: string | null,"chat_enabled"?: boolean,"code": string,"color"?: string,"created_at"?: string,"id"?: string,"is_weighted"?: boolean,"name": string,"period": string,"students_can_post"?: boolean,"teacher_id": string,"theme"?: string,"updated_at"?: string
                  }
                  Update: {
                    "archived_at"?: string | null,"banned_words"?: (string)[],"banner_url"?: string | null,"chat_enabled"?: boolean,"code"?: string,"color"?: string,"created_at"?: string,"id"?: string,"is_weighted"?: boolean,"name"?: string,"period"?: string,"students_can_post"?: boolean,"teacher_id"?: string,"theme"?: string,"updated_at"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "classes_teacher_id_fkey"
      columns: ["teacher_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_coin_ledger": {
                  Row: {
                    "created_at": string,"delta": number,"id": number,"reason": string,"ref_id": string | null,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "created_at"?: string,"delta": number,"id"?: never,"reason": string,"ref_id"?: string | null,"user_id": string
                  }
                  Update: {
                    "created_at"?: string,"delta"?: number,"id"?: never,"reason"?: string,"ref_id"?: string | null,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "coin_ledger_user_id_fkey"
      columns: ["user_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_grade_categories": {
                  Row: {
                    "class_id": string,"drop_lowest": number,"id": string,"name": string,"position": number,"weight": number
                  }
                  ComputedFields: never
                  Insert: {
                    "class_id": string,"drop_lowest"?: number,"id"?: string,"name": string,"position"?: number,"weight"?: number
                  }
                  Update: {
                    "class_id"?: string,"drop_lowest"?: number,"id"?: string,"name"?: string,"position"?: number,"weight"?: number
                  }
                  Relationships: [
                    {
      foreignKeyName: "grade_categories_class_id_fkey"
      columns: ["class_id"]
isOneToOne: false
      referencedRelation: "ce_classes"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_grades": {
                  Row: {
                    "assignment_id": string,"comment": string,"is_override": boolean,"points": number | null,"status": string | null,"student_id": string,"updated_at": string,"updated_by": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "assignment_id": string,"comment"?: string,"is_override"?: boolean,"points"?: number | null,"status"?: string | null,"student_id": string,"updated_at"?: string,"updated_by"?: string | null
                  }
                  Update: {
                    "assignment_id"?: string,"comment"?: string,"is_override"?: boolean,"points"?: number | null,"status"?: string | null,"student_id"?: string,"updated_at"?: string,"updated_by"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "grades_assignment_id_fkey"
      columns: ["assignment_id"]
isOneToOne: false
      referencedRelation: "ce_assignments"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "grades_student_id_fkey"
      columns: ["student_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "grades_updated_by_fkey"
      columns: ["updated_by"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_grading_periods": {
                  Row: {
                    "class_id": string,"ends_on": string,"id": string,"name": string,"position": number,"starts_on": string
                  }
                  ComputedFields: never
                  Insert: {
                    "class_id": string,"ends_on": string,"id"?: string,"name": string,"position"?: number,"starts_on": string
                  }
                  Update: {
                    "class_id"?: string,"ends_on"?: string,"id"?: string,"name"?: string,"position"?: number,"starts_on"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "grading_periods_class_id_fkey"
      columns: ["class_id"]
isOneToOne: false
      referencedRelation: "ce_classes"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_inventory": {
                  Row: {
                    "first_acquired_at": string,"item_id": string,"quantity": number,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "first_acquired_at"?: string,"item_id": string,"quantity"?: number,"user_id": string
                  }
                  Update: {
                    "first_acquired_at"?: string,"item_id"?: string,"quantity"?: number,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "inventory_item_id_fkey"
      columns: ["item_id"]
isOneToOne: false
      referencedRelation: "ce_items"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "inventory_user_id_fkey"
      columns: ["user_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_items": {
                  Row: {
                    "description": string,"id": string,"name": string,"price": number | null,"rarity": string,"slot": string,"sort": number
                  }
                  ComputedFields: never
                  Insert: {
                    "description"?: string,"id": string,"name": string,"price"?: number | null,"rarity": string,"slot": string,"sort"?: number
                  }
                  Update: {
                    "description"?: string,"id"?: string,"name"?: string,"price"?: number | null,"rarity"?: string,"slot"?: string,"sort"?: number
                  }
                  Relationships: [
                    
                  ]
                },"ce_live_results": {
                  Row: {
                    "answered": number,"coins_awarded": number,"correct": number,"rank": number,"score": number,"session_id": string,"team": string | null,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "answered"?: number,"coins_awarded"?: number,"correct"?: number,"rank": number,"score"?: number,"session_id": string,"team"?: string | null,"user_id": string
                  }
                  Update: {
                    "answered"?: number,"coins_awarded"?: number,"correct"?: number,"rank"?: number,"score"?: number,"session_id"?: string,"team"?: string | null,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "live_results_session_id_fkey"
      columns: ["session_id"]
isOneToOne: false
      referencedRelation: "ce_live_sessions"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "live_results_user_id_fkey"
      columns: ["user_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_live_sessions": {
                  Row: {
                    "assignment_id": string | null,"class_id": string,"created_at": string,"ended_at": string | null,"host_id": string,"id": string,"mode": string,"scheduled_for": string | null,"set_id": string | null,"settings": NonNullable<Json>,"started_at": string | null,"status": string,"title": string
                  }
                  ComputedFields: never
                  Insert: {
                    "assignment_id"?: string | null,"class_id": string,"created_at"?: string,"ended_at"?: string | null,"host_id": string,"id"?: string,"mode": string,"scheduled_for"?: string | null,"set_id"?: string | null,"settings"?: NonNullable<Json>,"started_at"?: string | null,"status"?: string,"title": string
                  }
                  Update: {
                    "assignment_id"?: string | null,"class_id"?: string,"created_at"?: string,"ended_at"?: string | null,"host_id"?: string,"id"?: string,"mode"?: string,"scheduled_for"?: string | null,"set_id"?: string | null,"settings"?: NonNullable<Json>,"started_at"?: string | null,"status"?: string,"title"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "live_sessions_assignment_id_fkey"
      columns: ["assignment_id"]
isOneToOne: false
      referencedRelation: "ce_assignments"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "live_sessions_class_id_fkey"
      columns: ["class_id"]
isOneToOne: false
      referencedRelation: "ce_classes"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "live_sessions_host_id_fkey"
      columns: ["host_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "live_sessions_set_id_fkey"
      columns: ["set_id"]
isOneToOne: false
      referencedRelation: "ce_question_sets"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_moderation_log": {
                  Row: {
                    "action": string,"class_id": string,"created_at": string,"details": string,"id": number,"moderator_id": string | null,"target_user": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "action": string,"class_id": string,"created_at"?: string,"details"?: string,"id"?: never,"moderator_id"?: string | null,"target_user"?: string | null
                  }
                  Update: {
                    "action"?: string,"class_id"?: string,"created_at"?: string,"details"?: string,"id"?: never,"moderator_id"?: string | null,"target_user"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "moderation_log_class_id_fkey"
      columns: ["class_id"]
isOneToOne: false
      referencedRelation: "ce_classes"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "moderation_log_moderator_id_fkey"
      columns: ["moderator_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "moderation_log_target_user_fkey"
      columns: ["target_user"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_pack_items": {
                  Row: {
                    "item_id": string,"pack_id": string,"weight": number
                  }
                  ComputedFields: never
                  Insert: {
                    "item_id": string,"pack_id": string,"weight": number
                  }
                  Update: {
                    "item_id"?: string,"pack_id"?: string,"weight"?: number
                  }
                  Relationships: [
                    {
      foreignKeyName: "pack_items_item_id_fkey"
      columns: ["item_id"]
isOneToOne: false
      referencedRelation: "ce_items"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "pack_items_pack_id_fkey"
      columns: ["pack_id"]
isOneToOne: false
      referencedRelation: "ce_packs"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_packs": {
                  Row: {
                    "color": string,"description": string,"id": string,"name": string,"price": number,"sort": number
                  }
                  ComputedFields: never
                  Insert: {
                    "color"?: string,"description"?: string,"id": string,"name": string,"price": number,"sort"?: number
                  }
                  Update: {
                    "color"?: string,"description"?: string,"id"?: string,"name"?: string,"price"?: number,"sort"?: number
                  }
                  Relationships: [
                    
                  ]
                },"ce_profiles": {
                  Row: {
                    "assignments_done": number,"avatar_color": string,"bio": string,"coins": number,"coins_spent": number,"created_at": string,"daily_streak": number,"display_name": string,"equipped_background": string | null,"equipped_body": string | null,"equipped_face": string | null,"equipped_head": string | null,"equipped_medal": string | null,"photo": string | null,"games_played": number,"games_won": number,"id": string,"is_admin": boolean,"last_daily_claim": string | null,"questions_answered": number,"questions_correct": number,"role": string,"updated_at": string,"xp": number
                  }
                  ComputedFields: never
                  Insert: {
                    "assignments_done"?: number,"avatar_color"?: string,"bio"?: string,"coins"?: number,"coins_spent"?: number,"created_at"?: string,"daily_streak"?: number,"display_name": string,"equipped_background"?: string | null,"equipped_body"?: string | null,"equipped_face"?: string | null,"equipped_head"?: string | null,"equipped_medal"?: string | null,"photo"?: string | null,"games_played"?: number,"games_won"?: number,"id": string,"is_admin"?: boolean,"last_daily_claim"?: string | null,"questions_answered"?: number,"questions_correct"?: number,"role": string,"updated_at"?: string,"xp"?: number
                  }
                  Update: {
                    "assignments_done"?: number,"avatar_color"?: string,"bio"?: string,"coins"?: number,"coins_spent"?: number,"created_at"?: string,"daily_streak"?: number,"display_name"?: string,"equipped_background"?: string | null,"equipped_body"?: string | null,"equipped_face"?: string | null,"equipped_head"?: string | null,"equipped_medal"?: string | null,"photo"?: string | null,"games_played"?: number,"games_won"?: number,"id"?: string,"is_admin"?: boolean,"last_daily_claim"?: string | null,"questions_answered"?: number,"questions_correct"?: number,"role"?: string,"updated_at"?: string,"xp"?: number
                  }
                  Relationships: [
                    {
      foreignKeyName: "profiles_equipped_background_fkey"
      columns: ["equipped_background"]
isOneToOne: false
      referencedRelation: "ce_items"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "profiles_equipped_body_fkey"
      columns: ["equipped_body"]
isOneToOne: false
      referencedRelation: "ce_items"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "profiles_equipped_face_fkey"
      columns: ["equipped_face"]
isOneToOne: false
      referencedRelation: "ce_items"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "profiles_equipped_head_fkey"
      columns: ["equipped_head"]
isOneToOne: false
      referencedRelation: "ce_items"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "profiles_equipped_medal_fkey"
      columns: ["equipped_medal"]
isOneToOne: false
      referencedRelation: "ce_items"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_question_keys": {
                  Row: {
                    "accepted_answers": (string)[],"correct_choices": (number)[],"explanation": string,"question_id": string,"set_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "accepted_answers"?: (string)[],"correct_choices"?: (number)[],"explanation"?: string,"question_id": string,"set_id": string
                  }
                  Update: {
                    "accepted_answers"?: (string)[],"correct_choices"?: (number)[],"explanation"?: string,"question_id"?: string,"set_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "question_keys_question_id_fkey"
      columns: ["question_id"]
isOneToOne: true
      referencedRelation: "ce_questions"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "question_keys_set_id_fkey"
      columns: ["set_id"]
isOneToOne: false
      referencedRelation: "ce_question_sets"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_question_sets": {
                  Row: {
                    "color": string,"created_at": string,"description": string,"id": string,"is_public": boolean,"owner_id": string,"question_count": number,"source_set_id": string | null,"subject": string,"title": string,"updated_at": string
                  }
                  ComputedFields: never
                  Insert: {
                    "color"?: string,"created_at"?: string,"description"?: string,"id"?: string,"is_public"?: boolean,"owner_id": string,"question_count"?: number,"source_set_id"?: string | null,"subject"?: string,"title": string,"updated_at"?: string
                  }
                  Update: {
                    "color"?: string,"created_at"?: string,"description"?: string,"id"?: string,"is_public"?: boolean,"owner_id"?: string,"question_count"?: number,"source_set_id"?: string | null,"subject"?: string,"title"?: string,"updated_at"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "question_sets_owner_id_fkey"
      columns: ["owner_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "question_sets_source_set_id_fkey"
      columns: ["source_set_id"]
isOneToOne: false
      referencedRelation: "ce_question_sets"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_questions": {
                  Row: {
                    "choices": (string)[],"created_at": string,"id": string,"image_url": string | null,"kind": string,"position": number,"prompt": string,"set_id": string,"time_limit": number
                  }
                  ComputedFields: never
                  Insert: {
                    "choices"?: (string)[],"created_at"?: string,"id"?: string,"image_url"?: string | null,"kind": string,"position"?: number,"prompt": string,"set_id": string,"time_limit"?: number
                  }
                  Update: {
                    "choices"?: (string)[],"created_at"?: string,"id"?: string,"image_url"?: string | null,"kind"?: string,"position"?: number,"prompt"?: string,"set_id"?: string,"time_limit"?: number
                  }
                  Relationships: [
                    {
      foreignKeyName: "questions_set_id_fkey"
      columns: ["set_id"]
isOneToOne: false
      referencedRelation: "ce_question_sets"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_reports": {
                  Row: {
                    "class_id": string,"created_at": string,"excerpt": string,"id": string,"reason": string,"reporter_id": string,"resolved_at": string | null,"resolved_by": string | null,"status": string,"target_id": string,"target_kind": string,"target_user": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "class_id": string,"created_at"?: string,"excerpt"?: string,"id"?: string,"reason": string,"reporter_id": string,"resolved_at"?: string | null,"resolved_by"?: string | null,"status"?: string,"target_id": string,"target_kind": string,"target_user"?: string | null
                  }
                  Update: {
                    "class_id"?: string,"created_at"?: string,"excerpt"?: string,"id"?: string,"reason"?: string,"reporter_id"?: string,"resolved_at"?: string | null,"resolved_by"?: string | null,"status"?: string,"target_id"?: string,"target_kind"?: string,"target_user"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "reports_class_id_fkey"
      columns: ["class_id"]
isOneToOne: false
      referencedRelation: "ce_classes"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "reports_reporter_id_fkey"
      columns: ["reporter_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "reports_resolved_by_fkey"
      columns: ["resolved_by"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "reports_target_user_fkey"
      columns: ["target_user"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_stream_likes": {
                  Row: {
                    "created_at": string,"post_id": string,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "created_at"?: string,"post_id": string,"user_id": string
                  }
                  Update: {
                    "created_at"?: string,"post_id"?: string,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "stream_likes_post_id_fkey"
      columns: ["post_id"]
isOneToOne: false
      referencedRelation: "ce_stream_posts"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "stream_likes_user_id_fkey"
      columns: ["user_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_stream_posts": {
                  Row: {
                    "assignment_id": string | null,"author_id": string | null,"body": string,"class_id": string,"created_at": string,"edited_at": string | null,"id": string,"kind": string,"live_session_id": string | null,"pinned": boolean
                  }
                  ComputedFields: never
                  Insert: {
                    "assignment_id"?: string | null,"author_id"?: string | null,"body": string,"class_id": string,"created_at"?: string,"edited_at"?: string | null,"id"?: string,"kind"?: string,"live_session_id"?: string | null,"pinned"?: boolean
                  }
                  Update: {
                    "assignment_id"?: string | null,"author_id"?: string | null,"body"?: string,"class_id"?: string,"created_at"?: string,"edited_at"?: string | null,"id"?: string,"kind"?: string,"live_session_id"?: string | null,"pinned"?: boolean
                  }
                  Relationships: [
                    {
      foreignKeyName: "stream_posts_assignment_id_fkey"
      columns: ["assignment_id"]
isOneToOne: false
      referencedRelation: "ce_assignments"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "stream_posts_author_id_fkey"
      columns: ["author_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "stream_posts_class_id_fkey"
      columns: ["class_id"]
isOneToOne: false
      referencedRelation: "ce_classes"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "stream_posts_live_session_id_fkey"
      columns: ["live_session_id"]
isOneToOne: false
      referencedRelation: "ce_live_sessions"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_stream_replies": {
                  Row: {
                    "author_id": string,"body": string,"class_id": string,"created_at": string,"id": string,"post_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "author_id": string,"body": string,"class_id": string,"created_at"?: string,"id"?: string,"post_id": string
                  }
                  Update: {
                    "author_id"?: string,"body"?: string,"class_id"?: string,"created_at"?: string,"id"?: string,"post_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "stream_replies_author_id_fkey"
      columns: ["author_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "stream_replies_class_id_fkey"
      columns: ["class_id"]
isOneToOne: false
      referencedRelation: "ce_classes"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "stream_replies_post_id_fkey"
      columns: ["post_id"]
isOneToOne: false
      referencedRelation: "ce_stream_posts"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_team_events": {
                  Row: {
                    "amount": number,"assignment_id": string,"created_at": string,"id": number,"kind": string,"target_team_id": string | null,"team_id": string,"user_id": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "amount"?: number,"assignment_id": string,"created_at"?: string,"id"?: never,"kind": string,"target_team_id"?: string | null,"team_id": string,"user_id"?: string | null
                  }
                  Update: {
                    "amount"?: number,"assignment_id"?: string,"created_at"?: string,"id"?: never,"kind"?: string,"target_team_id"?: string | null,"team_id"?: string,"user_id"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "team_events_assignment_id_fkey"
      columns: ["assignment_id"]
isOneToOne: false
      referencedRelation: "ce_assignments"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "team_events_target_team_id_fkey"
      columns: ["target_team_id"]
isOneToOne: false
      referencedRelation: "ce_teams"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "team_events_team_id_fkey"
      columns: ["team_id"]
isOneToOne: false
      referencedRelation: "ce_teams"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "team_events_user_id_fkey"
      columns: ["user_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_team_members": {
                  Row: {
                    "assignment_id": string,"team_id": string,"user_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "assignment_id": string,"team_id": string,"user_id": string
                  }
                  Update: {
                    "assignment_id"?: string,"team_id"?: string,"user_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "team_members_assignment_id_fkey"
      columns: ["assignment_id"]
isOneToOne: false
      referencedRelation: "ce_assignments"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "team_members_team_id_fkey"
      columns: ["team_id"]
isOneToOne: false
      referencedRelation: "ce_teams"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "team_members_user_id_fkey"
      columns: ["user_id"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_team_tiles": {
                  Row: {
                    "assignment_id": string,"claimed_at": string,"claimed_by": string | null,"team_id": string,"tile": number
                  }
                  ComputedFields: never
                  Insert: {
                    "assignment_id": string,"claimed_at"?: string,"claimed_by"?: string | null,"team_id": string,"tile": number
                  }
                  Update: {
                    "assignment_id"?: string,"claimed_at"?: string,"claimed_by"?: string | null,"team_id"?: string,"tile"?: number
                  }
                  Relationships: [
                    {
      foreignKeyName: "team_tiles_assignment_id_fkey"
      columns: ["assignment_id"]
isOneToOne: false
      referencedRelation: "ce_assignments"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "team_tiles_claimed_by_fkey"
      columns: ["claimed_by"]
isOneToOne: false
      referencedRelation: "ce_profiles"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "team_tiles_team_id_fkey"
      columns: ["team_id"]
isOneToOne: false
      referencedRelation: "ce_teams"
      referencedColumns: ["id"]
    }
                  ]
                },"ce_teams": {
                  Row: {
                    "assignment_id": string,"color": string,"id": string,"name": string,"position": number,"score": number
                  }
                  ComputedFields: never
                  Insert: {
                    "assignment_id": string,"color": string,"id"?: string,"name": string,"position"?: number,"score"?: number
                  }
                  Update: {
                    "assignment_id"?: string,"color"?: string,"id"?: string,"name"?: string,"position"?: number,"score"?: number
                  }
                  Relationships: [
                    {
      foreignKeyName: "teams_assignment_id_fkey"
      columns: ["assignment_id"]
isOneToOne: false
      referencedRelation: "ce_assignments"
      referencedColumns: ["id"]
    }
                  ]
                }
          }
          Views: {
            [_ in never]: never
          }
          Functions: {
            "ce__add_coins":
{ Args: { "p_delta": number,"p_reason": string,"p_ref"?: string,"p_user": string }; Returns: number
                           },
"ce__check_answer":
{ Args: { "p_question": string,"p_response": Json }; Returns: {
              "accepted_answers": (string)[],"correct_choices": (number)[],"explanation": string,"is_correct": boolean
            }[]
                           },
"ce__ensure_teams":
{ Args: { "p_assignment": string }; Returns: undefined
                           },
"ce__grant_item":
{ Args: { "p_item": string,"p_user": string }; Returns: boolean
                           },
"ce__grant_medal":
{ Args: { "p_medal": string,"p_user": string }; Returns: boolean
                           },
"ce__require_admin":
{ Args: Record<PropertyKey, never>; Returns: undefined
                           },
"ce__sync_grade":
{ Args: { "p_assignment": string,"p_user": string }; Returns: number
                           },
"ce_admin_create_test_users":
{ Args: { "p_class"?: string,"p_count": number,"p_role"?: string }; Returns: {
              "display_name": string,"email": string
            }[]
                           },
"ce_admin_delete_test_users":
{ Args: Record<PropertyKey, never>; Returns: number
                           },
"ce_admin_delete_user":
{ Args: { "p_user": string }; Returns: undefined
                           },
"ce_admin_end_live_sessions":
{ Args: Record<PropertyKey, never>; Returns: number
                           },
"ce_admin_get_settings":
{ Args: Record<PropertyKey, never>; Returns: Json
                           },
"ce_admin_grant_all_items":
{ Args: { "p_user": string }; Returns: number
                           },
"ce_admin_grant_coins":
{ Args: { "p_amount": number,"p_user": string }; Returns: number
                           },
"ce_admin_join_class":
{ Args: { "p_class": string }; Returns: undefined
                           },
"ce_admin_leave_class":
{ Args: { "p_class": string }; Returns: undefined
                           },
"ce_admin_list_classes":
{ Args: Record<PropertyKey, never>; Returns: {
              "archived": boolean,"assignments": number,"code": string,"color": string,"created_at": string,"i_am_member": boolean,"id": string,"name": string,"period": string,"students": number,"teacher_id": string,"teacher_name": string
            }[]
                           },
"ce_admin_list_users":
{ Args: { "p_limit"?: number,"p_search"?: string }; Returns: {
              "classes": number,"coins": number,"created_at": string,"display_name": string,"email": string,"id": string,"is_admin": boolean,"last_sign_in_at": string,"role": string
            }[]
                           },
"ce_admin_reset_daily":
{ Args: { "p_user": string }; Returns: undefined
                           },
"ce_admin_set_admin":
{ Args: { "p_user": string,"p_value": boolean }; Returns: undefined
                           },
"ce_admin_set_blocked_word":
{ Args: { "p_blocked": boolean,"p_word": string }; Returns: undefined
                           },
"ce_admin_set_role":
{ Args: { "p_role": string,"p_user": string }; Returns: undefined
                           },
"ce_admin_set_teacher_code":
{ Args: { "p_code": string }; Returns: undefined
                           },
"ce_admin_stats":
{ Args: Record<PropertyKey, never>; Returns: Json
                           },
"ce_answer_question":
{ Args: { "p_attempt": string,"p_question": string,"p_response": Json }; Returns: Json
                           },
"ce_can_access_assignment":
{ Args: { "p_assignment": string }; Returns: boolean
                           },
"ce_can_access_class":
{ Args: { "p_class": string }; Returns: boolean
                           },
"ce_can_view_set":
{ Args: { "p_set": string }; Returns: boolean
                           },
"ce_can_view_set_keys":
{ Args: { "p_set": string }; Returns: boolean
                           },
"ce_claim_daily_reward":
{ Args: Record<PropertyKey, never>; Returns: Json
                           },
"ce_clean_text":
{ Args: { "p_extra"?: (string)[],"p_text": string }; Returns: string
                           },
"ce_copy_set":
{ Args: { "p_set": string }; Returns: {
              "color": string,
"created_at": string,
"description": string,
"id": string,
"is_public": boolean,
"owner_id": string,
"question_count": number,
"source_set_id": string | null,
"subject": string,
"title": string,
"updated_at": string
            }
                          SetofOptions: {
        from: "*"
        to: "question_sets"
        isOneToOne: true
        isSetofReturn: false
      } },
"ce_create_class":
{ Args: { "p_name": string,"p_period": string,"p_weighted"?: boolean }; Returns: {
              "archived_at": string | null,
"banned_words": (string)[],
"banner_url": string | null,
"chat_enabled": boolean,
"code": string,
"color": string,
"created_at": string,
"id": string,
"is_weighted": boolean,
"name": string,
"period": string,
"students_can_post": boolean,
"teacher_id": string,
"theme": string,
"updated_at": string
            }
                          SetofOptions: {
        from: "*"
        to: "classes"
        isOneToOne: true
        isSetofReturn: false
      } },
"ce_create_live_session":
{ Args: { "p_category"?: string,"p_class": string,"p_graded"?: boolean,"p_mode": string,"p_points"?: number,"p_scheduled_for"?: string,"p_set": string,"p_settings"?: Json,"p_title": string }; Returns: {
              "assignment_id": string | null,
"class_id": string,
"created_at": string,
"ended_at": string | null,
"host_id": string,
"id": string,
"mode": string,
"scheduled_for": string | null,
"set_id": string | null,
"settings": NonNullable<Json>,
"started_at": string | null,
"status": string,
"title": string
            }
                          SetofOptions: {
        from: "*"
        to: "live_sessions"
        isOneToOne: true
        isSetofReturn: false
      } },
"ce_delete_my_account":
{ Args: Record<PropertyKey, never>; Returns: undefined
                           },
"ce_finish_live_session":
{ Args: { "p_results": Json,"p_session": string }; Returns: Json
                           },
"ce_generate_class_code":
{ Args: Record<PropertyKey, never>; Returns: string
                           },
"ce_has_blocked_word":
{ Args: { "p_extra"?: (string)[],"p_text": string }; Returns: boolean
                           },
"ce_is_admin":
{ Args: Record<PropertyKey, never>; Returns: boolean
                           },
"ce_is_assignment_open":
{ Args: { "a": Omit<Database["public"]['Tables']["ce_assignments"]['Row'], Database["public"]['Tables']["ce_assignments"]['ComputedFields']> }; Returns: boolean
                           },
"ce_is_class_student":
{ Args: { "p_class": string }; Returns: boolean
                           },
"ce_is_class_teacher":
{ Args: { "p_class": string }; Returns: boolean
                           },
"ce_is_muted":
{ Args: { "p_class": string }; Returns: boolean
                           },
"ce_is_teacher":
{ Args: Record<PropertyKey, never>; Returns: boolean
                           },
"ce_join_class":
{ Args: { "p_code": string }; Returns: {
              "archived_at": string | null,
"banned_words": (string)[],
"banner_url": string | null,
"chat_enabled": boolean,
"code": string,
"color": string,
"created_at": string,
"id": string,
"is_weighted": boolean,
"name": string,
"period": string,
"students_can_post": boolean,
"teacher_id": string,
"theme": string,
"updated_at": string
            }
                          SetofOptions: {
        from: "*"
        to: "classes"
        isOneToOne: true
        isSetofReturn: false
      } },
"ce_live_topic_allowed":
{ Args: { "p_topic": string,"p_write": boolean }; Returns: boolean
                           },
"ce_normalize_answer":
{ Args: { "p": string }; Returns: string
                           },
"ce_owns_set":
{ Args: { "p_set": string }; Returns: boolean
                           },
"ce_pick_class_color":
{ Args: { "p_teacher": string }; Returns: string
                           },
"ce_purchase_item":
{ Args: { "p_item_id": string }; Returns: Json
                           },
"ce_purchase_pack":
{ Args: { "p_pack_id": string }; Returns: Json
                           },
"ce_rarity_refund":
{ Args: { "p_rarity": string }; Returns: number
                           },
"ce_record_class_visit":
{ Args: { "p_class": string }; Returns: undefined
                           },
"ce_regenerate_class_code":
{ Args: { "p_class": string }; Returns: string
                           },
"ce_remove_student":
{ Args: { "p_class": string,"p_user": string }; Returns: undefined
                           },
"ce_save_set_questions":
{ Args: { "p_questions": Json,"p_set": string }; Returns: number
                           },
"ce_set_mute":
{ Args: { "p_class": string,"p_minutes": number,"p_user": string }; Returns: string
                           },
"ce_shares_class":
{ Args: { "p_other": string }; Returns: boolean
                           },
"ce_start_attempt":
{ Args: { "p_assignment": string }; Returns: {
              "answered_count": number,
"assignment_id": string,
"coins_awarded": number,
"correct_count": number,
"credits": number,
"game_score": number,
"id": string,
"is_late": boolean,
"last_answer_at": string | null,
"percent": number | null,
"question_order": (string)[],
"started_at": string,
"status": string,
"submitted_at": string | null,
"team_id": string | null,
"total_answers": number,
"total_correct": number,
"user_id": string
            }
                          SetofOptions: {
        from: "*"
        to: "attempts"
        isOneToOne: true
        isSetofReturn: false
      } },
"ce_submit_attempt":
{ Args: { "p_attempt": string,"p_game_score"?: number }; Returns: Json
                           },
"ce_team_claim_tile":
{ Args: { "p_attempt": string,"p_tile": number }; Returns: Json
                           },
"ce_team_open_chest":
{ Args: { "p_attempt": string }; Returns: Json
                           },
"ce_valid_mode":
{ Args: { "p_mode": string,"p_play_type": string }; Returns: boolean
                           }
          }
          Enums: {
            [_ in never]: never
          }
          CompositeTypes: {
            [_ in never]: never
          }
        }
}

type DatabaseWithoutInternals = Omit<Database, '__InternalSupabase'>

type DefaultSchema = DatabaseWithoutInternals[Extract<keyof Database, "public">]

export type Tables<
  DefaultSchemaTableNameOrOptions extends
    | keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
        DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
      DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])[TableName] extends {
      Row: infer R
    }
    ? R
    : never
  : DefaultSchemaTableNameOrOptions extends keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
  ? (DefaultSchema["Tables"] & DefaultSchema["Views"])[DefaultSchemaTableNameOrOptions] extends {
      Row: infer R
    }
    ? R
    : never
  : never

export type TablesInsert<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Insert: infer I
    }
    ? I
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
  ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
      Insert: infer I
    }
    ? I
    : never
  : never

export type TablesUpdate<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Update: infer U
    }
    ? U
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
  ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
      Update: infer U
    }
    ? U
    : never
  : never

export type Enums<
  DefaultSchemaEnumNameOrOptions extends
    | keyof DefaultSchema["Enums"]
    | { schema: keyof DatabaseWithoutInternals },
  EnumName extends DefaultSchemaEnumNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"]
    : never = never
> = DefaultSchemaEnumNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"][EnumName]
  : DefaultSchemaEnumNameOrOptions extends keyof DefaultSchema["Enums"]
  ? DefaultSchema["Enums"][DefaultSchemaEnumNameOrOptions]
  : never

export type CompositeTypes<
  PublicCompositeTypeNameOrOptions extends
    | keyof DefaultSchema["CompositeTypes"]
    | { schema: keyof DatabaseWithoutInternals },
  CompositeTypeName extends PublicCompositeTypeNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"]
    : never = never
> = PublicCompositeTypeNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"][CompositeTypeName]
  : PublicCompositeTypeNameOrOptions extends keyof DefaultSchema["CompositeTypes"]
  ? DefaultSchema["CompositeTypes"][PublicCompositeTypeNameOrOptions]
  : never

export const Constants = {
  "graphql_public": {
          Enums: {
            
          }
        },"public": {
          Enums: {
            
          }
        }
} as const
