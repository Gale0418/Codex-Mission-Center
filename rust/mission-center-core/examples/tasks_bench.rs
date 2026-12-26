//! cargo run --release --offline -p mission-center-core --example tasks_bench -- 1000
use mission_center_core::{TaskStatus, parse_tasks_markdown};
use std::{fmt::Write, hint::black_box, time::Instant};

fn main() {
    let mut args = std::env::args().skip(1);
    let n: usize = args
        .next()
        .unwrap_or_else(|| "1000".into())
        .parse()
        .unwrap();
    let sections: usize = args.next().unwrap_or_else(|| "1".into()).parse().unwrap();
    assert!(n > 0 && (1..=n).contains(&sections));
    let mut input = String::new();
    for i in 0..n {
        if i % n.div_ceil(sections) == 0 {
            input.push_str("\n## 工作\n| ID | Title | Status | Priority | Depends on | Notes |\n| --- | --- | --- | --- | --- | --- |\n");
        }
        let title = if i % 13 == 0 {
            "切換 \\| 場景"
        } else {
            "任務"
        };
        writeln!(
            input,
            "| MC-{i:06} | {title} {i} | Ready | P{} | | 已核對 |",
            i % 4
        )
        .unwrap();
    }
    let start = Instant::now();
    let tasks = parse_tasks_markdown(black_box(&input)).expect("valid benchmark table");
    let us = start.elapsed().as_micros();
    assert_eq!(tasks.len(), n);
    for (i, task) in tasks.iter().enumerate() {
        assert_eq!(task.id, format!("MC-{i:06}"));
        assert_eq!(task.status, TaskStatus::Ready);
        assert_eq!(task.priority, format!("P{}", i % 4));
        assert_eq!(task.notes, "已核對");
        assert!(task.title.ends_with(&i.to_string()));
        assert_eq!(task.title.contains('|'), i % 13 == 0);
    }
    println!("rows={n} sections={sections} bytes={} us={us}", input.len());
}
