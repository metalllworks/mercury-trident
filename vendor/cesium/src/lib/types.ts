import type { Database } from './database.types';

type Tables = Database['public']['Tables'];
export type Row<T extends keyof Tables> = Tables[T]['Row'];

export type Profile = Row<'ce_profiles'>;
export type ClassRow = Row<'ce_classes'>;
export type ClassMember = Row<'ce_class_members'>;
export type QuestionSet = Row<'ce_question_sets'>;
export type Question = Row<'ce_questions'>;
export type QuestionKey = Row<'ce_question_keys'>;
export type Assignment = Row<'ce_assignments'>;
export type Attempt = Row<'ce_attempts'>;
export type Grade = Row<'ce_grades'>;
export type GradeCategory = Row<'ce_grade_categories'>;
export type GradingPeriod = Row<'ce_grading_periods'>;
export type LiveSession = Row<'ce_live_sessions'>;
export type LiveResult = Row<'ce_live_results'>;
export type StreamPost = Row<'ce_stream_posts'>;
export type StreamReply = Row<'ce_stream_replies'>;
export type ChatMessage = Row<'ce_chat_messages'>;
export type Report = Row<'ce_reports'>;
export type Item = Row<'ce_items'>;
export type Pack = Row<'ce_packs'>;
export type Team = Row<'ce_teams'>;
export type TeamTile = Row<'ce_team_tiles'>;
export type TeamEvent = Row<'ce_team_events'>;

export type Role = 'student' | 'teacher';
export type PlayType = 'solo' | 'team' | 'live';
export type Slot = 'head' | 'face' | 'body' | 'background' | 'medal';
export type Rarity = 'common' | 'uncommon' | 'rare' | 'epic' | 'legendary' | 'mythic';

/** A class with the teacher's name attached (what most screens need). */
export interface ClassWithTeacher extends ClassRow {
  teacher_name: string;
  visited_at: string | null;
  display_color: string;
}

export interface AvatarLook {
  color: string;
  head: string | null;
  face: string | null;
  body: string | null;
  background: string | null;
  medal?: string | null;
  photo?: string | null;
}

export function lookFromProfile(p: Pick<Profile, 'avatar_color' | 'equipped_head' | 'equipped_face' | 'equipped_body' | 'equipped_background' | 'equipped_medal'> & { photo?: string | null }): AvatarLook {
  return {
    color: p.avatar_color,
    head: p.equipped_head,
    face: p.equipped_face,
    body: p.equipped_body,
    background: p.equipped_background,
    medal: p.equipped_medal,
    photo: p.photo ?? null,
  };
}
