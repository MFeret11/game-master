// What the server sends the pages, for the type checker (tools/check_types.py). The
// browser never loads this file. tests/test_types.py checks it against the server, so
// a field added, renamed or dropped there has to change here too.

export type Side = number[];                 // players, as indexes into Night.players
export type Kind = "1v1" | "2v2" | "3v3" | "2v2v2" | "free-for-all";

// The night (night.view) ------------------------------------------------------------

export interface Night {
  id: number;
  at: number;                                // the step of the night: every tap sends it back
  phase: "lobby" | "plan" | "captains" | "dealing" | "draft" | "teams" | "call" | "group" | "group_play" | "games" | "veto" | "names"
    | "ready" | "play" | "rest" | "awards" | "finalists" | "final_pick" | "final_play" | "end";
  drawing: boolean;                          // the TV is putting on a show: nothing to tap but Skip
  round: number;
  rounds: number;
  wave: number;                              // the half of the round that's on: 0 or 1
  plan: boolean[];                           // every round tonight: is it a group game?
  cadence: "turns" | "challenges" | "groups" | "only";
  kinds: Kind[];                             // the kinds of match that can be drawn
  teams_by: "captains" | "random";
  dealt: number[];                           // teams at random: the players, in the order they come up
  group_round: boolean | null;
  next_is_group: boolean;
  last_round: boolean;
  teams: string[];
  players: Player[];
  captains: number[];
  shown: number;                             // captains who were tapped by hand
  picking: number | null;                    // the team whose pick it is
  roller: number | null;
  pick: Game | null;                         // the group game, or the final's
  sides: GroupSide[];
  matches: Match[];
  vetoed: boolean;
  spin: Spin | null;
  spot: Spot | null;
  opened: Opened | null;
  said: Said | null;
  left: number | null;                       // seconds left of the wave or the break
  song: number;                              // how long the "come sit down" song lasts
  own_song: boolean;
  scores_hidden: boolean;
  awards: Award[];
  finalists: number[];
  final_games: string[];
  champion: number | null;
  challenges: Listed[];
  group_games: ListedGroup[];
  undo: string | null;
}

export interface Player {
  id: string;                                // how a guest's phone knows who it is
  name: string;
  team: number | null;
  points: number | null;                     // null while the scores are hidden
  skip: boolean;
  out: boolean;
  home: boolean;
}

export interface Game {
  name: string;
  rule: string;
  judged: boolean;
  opens: string;
  place: string;
  bag: number | null;
}

export interface Match {
  wave: number;                              // the half it's in
  game: Game;
  kind: Kind;
  sides: Side[];
  judges: number[];
  panel: boolean;                            // its judges vote; if not, someone taps the winner
  voted: number[];
  winner: number | null;
  rerolled: boolean;
}

export interface GroupSide { name: string; team: number | null; players: number[]; }
export interface Spin { n: number; match: number; player: number | null; }
export interface Said { n: number; text: string; }
export interface Award { name: string; why: string; players: number[]; team: number | null; }
export interface Opened { game: "survey" | "peril" | "roulette"; label: string; over: boolean; winners: number[]; }
export interface Listed { name: string; play: Kind[]; used: boolean; }
export interface ListedGroup { name: string; used: boolean; }

export interface Spot {
  match: number;
  n: number;
  show: string | null;
  has_secret: boolean;
  can_change: boolean;
  seconds: number | null;
  going: boolean;
  left: number | null;
}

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
  played: string[];
  twice: string[];
  score: ShelfScore;                     // rounds, if someone taps them in
  wins: ShelfWin[];                      // matches, the same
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
  on_tv: "shelf" | "night" | "peril" | "survey" | "roulette" | null;
  shelf: Shelf;
  night: Night | null;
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
