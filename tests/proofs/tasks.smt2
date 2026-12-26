; z3 tests/proofs/tasks.smt2
; Expect sat for each set of premises followed by unsat for the negated property.
; These are mathematical models. See task_properties.rs, hud_tasks.rs and
; derived_views.rs for the corresponding executable finite-domain checks.
(set-logic QF_LIA)
(define-fun min2 ((x Int) (y Int)) Int (ite (< x y) x y))
(define-fun max2 ((x Int) (y Int)) Int (ite (> x y) x y))

; Backlog=0, Ready=1, In Progress=2, Review=3, Done=4, Blocked=5.
(declare-const src Int)
(declare-const dst Int)
(define-fun can () Bool
  (or (= src dst) (= dst 2)
      (and (= dst 5) (<= src 3))
      (and (= src 0) (= dst 1))
      (and (= src 2) (= dst 3))
      (and (= src 3) (= dst 4))))
(define-fun after () Int (ite can dst src))
(push)
(assert (and (<= 0 src) (<= src 5) (<= 0 dst) (<= dst 5)))
(check-sat)
(assert (not (and (=> (and (= after 4) (distinct src 4)) (= src 3))
                  (=> (not can) (= src after))
                  (=> (and (= src 4) (distinct src after)) (= after 2))
                  (=> (= src dst) can))))
(check-sat)
(pop)

; Show both accepted and rejected attempts to enter Done are possible.
(push)
(assert (and (= src 3) (= dst 4)))
(check-sat)
(assert (distinct after 4))
(check-sat)
(pop)
(push)
(assert (and (= src 2) (= dst 4)))
(check-sat)
(assert (distinct after 2))
(check-sat)
(pop)

; Inductive lexer step. A pair of slashes emits one slash and leaves the
; interpretation of the final pipe unchanged. Base cases are 0 (border)
; and 1 (literal pipe). Escaped content can end in any number of slashes.
(declare-const k Int)
(define-fun border ((n Int)) Bool (= (mod n 2) 0))
(push)
(assert (>= k 0))
(check-sat)
(assert (not (and (border 0) (not (border 1))
                  (= (border k) (border (+ k 2))) (border (* 2 k))
                  (= (div (+ k 2) 2) (+ (div k 2) 1)))))
(check-sat)
(pop)

; With distinct IDs, a sorted prefix of six Ready tasks suffices. If there
; are more, at most p of the first six can overlap p already selected tasks.
(declare-const p Int)
(declare-const overlap Int)
(declare-const ready Int)
(push)
(assert (and (<= 0 p) (<= p 6) (> ready 6) (<= 0 overlap) (<= overlap p)))
(check-sat)
(assert (< (- 6 overlap) (- 6 p)))
(check-sat)
(pop)

; From the canonical input take at most ten open tasks, skip the oldest
; completed tasks, and exclude any selected IDs that exceed the wire limit.
(declare-const opened Int)
(declare-const done Int)
(declare-const omitted Int)
(define-fun active () Int (min2 opened 10))
(define-fun skipped () Int (max2 0 (- done (- 15 active))))
(define-fun chosen () Int (+ active (- done skipped)))
(define-fun visible () Int (- chosen omitted))
(define-fun hidden () Int (- (+ opened done) visible))
(push)
(assert (and (>= opened 0) (>= done 0) (<= 0 omitted) (<= omitted chosen)))
(check-sat)
(assert (not (and (<= 0 visible) (<= visible 15)
                  (= chosen (min2 15 (+ active done)))
                  (>= hidden omitted) (= (+ visible hidden) (+ done opened))
                  (= hidden (+ (- opened active) skipped omitted)))))
(check-sat)
(pop)

; A validated causal parent is an earlier row. Starting at row i, every hop
; decreases the remaining non-negative rank. The step proves the inductive
; bound row <= i - hops. Thus i+1 hops, including a cycle, are impossible.
(declare-const i Int)
(declare-const row Int)
(declare-const parent Int)
(declare-const hops Int)
(push)
(assert (and (>= i 0) (>= hops 0) (<= 0 parent) (< parent row) (<= row (- i hops))))
(check-sat)
(assert (not (and (<= parent (- i (+ hops 1))) (<= (+ hops 1) i) (< parent i))))
(check-sat)
(pop)

; A new link adds its UTF-8 bytes, a comma, and possibly one extra byte
; for the root's "false" instead of "true". Once a non-root candidate
; exceeds the budget, extending it with older parents cannot make it fit.
(declare-const used Int)
(declare-const bytes Int)
(declare-const older Int)
(declare-const budget Int)
(declare-const root Bool)
(push)
(assert (and (>= used 0) (> bytes 0) (>= older 0) (>= budget 0) (> (+ used bytes 1) budget)))
(check-sat)
(assert (<= (+ used bytes 1 older (ite root 1 0)) budget))
(check-sat)
(pop)

; A pulse remains part of the historical chain. Only a non-Done canonical
; task with an existing pulse can expose that action at handoff time.
(declare-const hasTask Bool)
(declare-const hasPulse Bool)
(define-fun offer () Bool (and hasTask hasPulse (distinct src 4)))
(push)
(assert (and hasTask hasPulse (= src 4)))
(check-sat)
(assert offer)
(check-sat)
(pop)
