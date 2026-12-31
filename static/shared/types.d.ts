// What the server sends the pages, for the type checker (tools/check_types.py). The
// browser never loads this file. tests/test_types.py checks it against the server, so
// a field added, renamed or dropped there has to change here too.

// Peril (peril.view) ------------------------------------------------------------------

export interface Peril {
  id: number;
  status: "setup" | "board" | "final" | "done";
  difficulty: string;
  double_troubles: boolean;
  next_names: string[];
  teams: PerilTeam[];
  min_teams: number;
  max_teams: number;
  winners: number[];
  categories: Category[];
  clue: Clue | null;
  final: Final | null;
  clues_left: number;
  undo: string | null;
  next_team: number | null;
}

export interface PerilTeam { team: number; name: string; score: number; max_wager: number; }
export interface Category { col: number; name: string; note: string | null; clues: Square[]; }
export interface Square { id: number; value: number; done: boolean; won_by: number | null; }
export interface WagerLimit { team: number; min: number; max: number; }

export interface Clue {
  id: number;
  category: string;
  note: string | null;
  value: number;
  text: string | null;
  phase: "wager" | "reading" | "open" | "buzzed" | "revealed";
  buzzed: number | null;
  missed: number[];
  winner: number | null;
  double_trouble: boolean;
  wager: number | null;
  wager_limits: WagerLimit[] | null;
  suggested_team: number | null;
  response: string | null;
  buzz_seconds: number;
  buzz_left: number | null;
  answer_seconds: number;
  answer_left: number | null;
}

export interface Final {
  phase: "category" | "clue" | "revealed";
  category: string;
  text: string | null;
  response: string | null;
  seconds: number;
  seconds_left: number | null;
  scored: number[];
}

// Household Quarrel (survey.view) -------------------------------------------------------

export interface Survey {
  id: number;
  status: "setup" | "rounds" | "done";
  rounds: number;
  round_choices: number[];
  finale: number;
  teams: SurveyTeam[];
  next_names: string[];
  round: Round | null;
  winners: number[];
  undo: string | null;
}

export interface SurveyTeam { team: number; name: string; score: number; }

export interface Round {
  number: number;
  of: number;
  multiplier: number;
  sudden_death: boolean;
  question: string | null;
  question_shown: boolean;
  phase: "faceoff" | "choose" | "play" | "steal" | "over";
  buzzed: number | null;
  answering: number | null;
  to_beat: number | null;
  second_answer: boolean;
  faceoff_winner: number | null;
  control: number | null;
  strikes: number;
  faceoff_misses: number;
  bank: number;
  pot: number;
  winner: number | null;
  stolen: boolean;
  steal_missed: boolean;
  strikes_to_steal: number;
  can_swap: boolean;
  answers: Answer[];
}

export interface Answer { rank: number; up: boolean; scored: boolean; text: string | null; points: number | null; }

// Messages (live.py) -----------------------------------------------------------------------

// The shelf (gamemaster/shelf/tonight.py has what each one means).
export interface ShelfGame {
  name: string; rule: string; who: string[]; needs: string[] | null; seconds: number | null;
  judged: boolean; finale: boolean; opens: string;
}
export interface ShelfPlayer { id: string; name: string; rival: string | null; team: "red" | "blue" | null; }
export interface ShelfReveal { start: number; order: string[][]; }
export interface ShelfOut { name: string; size: string; red: string[]; blue: string[]; won: "red" | "blue" | null; }   // who plays it, by id
export interface ShelfScore { red: number; blue: number; }
export interface ShelfWin { winners: string[]; losers: string[]; }
export interface ShelfDraw {
  kind: "room" | "split" | "finale" | "one"; judges: boolean; start: number; seconds: number;
  games: ShelfOut[];
  passed: string[];                      // swapped away
}
export interface Shelf {
  at: number;
  scene: "shelf" | "teams" | "supplies";
  players: ShelfPlayer[];
  reveal: ShelfReveal | null;
  off: string[];
  picked: string[];                      // games someone asked for: drawn first
  played: string[];
  twice: string[];
  met: string[][];                       // who has played whom, [red, blue]
  score: ShelfScore;                     // rounds, if someone taps them in
  wins: ShelfWin[];                      // matches, the same
  points: Record<string, number>;        // by player: their team's rounds and their own matches
  season_won: "red" | "blue" | null;     // the first team to win enough rounds
  draw: ShelfDraw | null;
  held: string | null;
  lid: boolean;
  clock: number | null;
  playing: string | null;
  games: ShelfGame[];
  left: Record<string, number>;          // how many could still be drawn: room, 1v1, 2v2, 3v3, finale
  problem: string;                       // what's wrong with the games file
  undo: string | null;                   // what Undo would take back
  now: number;                           // the server's clock
  draw_seconds: number; pair_seconds: number; call_seconds: number;
}

export interface State {
  version: number;
  on_tv: "shelf" | "peril" | "survey" | "roulette" | null;
  shelf: Shelf;
  peril: Peril | null;
  survey: Survey | null;
}

export interface Pad { id: string; name: string; pressed: number[]; }

// How many phones buzz for each team, by its number.
export type PhoneCounts = Record<string, number>;

export type Message =
  | { type: "state"; state: State }
  | { type: "pads"; pads: Pad[] }
  | { type: "phones"; judges: number; changing_judge: boolean; peril: PhoneCounts; survey: PhoneCounts }
  | { type: "hello"; app: string }
  | { type: "pong" | "addresses" | "judge_changed" | "get_ready" | "here" };
