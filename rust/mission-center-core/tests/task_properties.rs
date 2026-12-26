//! 任務表格的可逆性、分區及生命週期規則。無需外部亂數或測試套件。
use mission_center_core::{
    CoreError, TaskStatus, can_transition, parse_tasks_markdown, split_cells, transition_status,
};

const HEADER: &str = "| ID | Title | Status |\n| --- | --- | --- |\n";

#[test]
fn escaped_cells_round_trip_including_a_backslash_next_to_the_final_border() {
    let alphabet = ['界', 'a', '\\', '|', '🦀'];
    for n in 0..=6 {
        for mut code in 0..alphabet.len().pow(n) {
            let value: String = (0..n)
                .map(|_| {
                    let ch = alphabet[code % alphabet.len()];
                    code /= alphabet.len();
                    ch
                })
                .collect();
            let encoded = value.replace('\\', "\\\\").replace('|', "\\|");
            for line in [format!("|A|{encoded}|"), format!(" | A | {encoded} | ")] {
                let cells = split_cells(&line).unwrap();
                assert_eq!(cells, ["A", &value], "{line:?}");
            }
        }
    }
    for n in 0..=64 {
        let tail = "\\".repeat(n);
        assert_eq!(split_cells(&format!("|X|a{tail}")).is_err(), n % 2 == 1);
        let row = format!("|X|a{tail}|");
        let expected = format!(
            "a{}{}",
            "\\".repeat(n / 2),
            if n % 2 == 1 { "|" } else { "" }
        );
        assert_eq!(split_cells(&row).unwrap(), ["X", &expected]);
    }
}

#[test]
fn sections_cannot_hide_a_duplicate_or_change_source_order() {
    for count in 1..=48 {
        let rows: Vec<_> = (0..count)
            .map(|i| format!("| T{i} | 任務 \\| {i} | Review |\n"))
            .collect();
        let reference = parse_tasks_markdown(&format!("{HEADER}{}", rows.concat())).unwrap();
        for split in 1..=count {
            let mut source = format!(
                "{HEADER}{}\n## 移轉\n\n{HEADER}{}",
                rows[..split].concat(),
                rows[split..].concat()
            );
            assert_eq!(parse_tasks_markdown(&source).unwrap(), reference);
            source.push_str(&rows[split - 1]);
            assert_eq!(
                parse_tasks_markdown(&source),
                Err(CoreError::DuplicateTaskId(format!("T{}", split - 1)))
            );
        }
    }
}

#[test]
fn review_is_required_and_rejected_transitions_are_atomic() {
    use TaskStatus::{Backlog, Blocked, Done, InProgress, Ready, Review};
    let states = [Backlog, Ready, InProgress, Review, Done, Blocked];
    let allowed = [
        vec![Backlog, Ready, InProgress, Blocked],
        vec![Ready, InProgress, Blocked],
        vec![InProgress, Review, Blocked],
        vec![Review, Done, InProgress, Blocked],
        vec![Done, InProgress],
        vec![Blocked, InProgress],
    ];
    let mut task = parse_tasks_markdown(&format!("{HEADER}| A | 驗收 | Backlog |"))
        .unwrap()
        .remove(0);
    for (i, from) in states.iter().enumerate() {
        for to in states {
            task.status = *from;
            let mut expected = task.clone();
            let ok = allowed[i].contains(&to);
            if ok {
                expected.status = to;
            }
            assert_eq!(can_transition(*from, to), ok);
            assert_eq!(transition_status(&mut task, to).is_ok(), ok);
            assert_eq!(task, expected);
            if *from != Done && task.status == Done {
                assert_eq!(*from, Review);
            }
        }
    }
}
