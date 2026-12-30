use std::collections::HashMap;

pub mod graph {
    use std::collections::HashMap;

    pub mod graph_items {
        pub mod node {
            use std::collections::HashMap;

            #[derive(Debug, PartialEq, Eq, Clone)]
            pub struct Node {
                name: String,
                attrs: HashMap<String, String>,
            }

            impl Node {
                pub fn new(name: &str) -> Self {
                    Self {
                        name: name.to_string(),
                        attrs: HashMap::new(),
                    }
                }

                pub fn with_attr(mut self, key: &str, value: &str) -> Self {
                    self.attrs.insert(key.to_string(), value.to_string());
                    self
                }

                pub fn name(&self) -> &str {
                    &self.name
                }

                pub fn attrs(&self) -> &HashMap<String, String> {
                    &self.attrs
                }
            }
        }

        pub mod edge {
            use std::collections::HashMap;

            #[derive(Debug, PartialEq, Eq, Clone)]
            pub struct Edge {
                from: String,
                to: String,
                attrs: HashMap<String, String>,
            }

            impl Edge {
                pub fn new(from: &str, to: &str) -> Self {
                    Self {
                        from: from.to_string(),
                        to: to.to_string(),
                        attrs: HashMap::new(),
                    }
                }

                pub fn with_attr(mut self, key: &str, value: &str) -> Self {
                    self.attrs.insert(key.to_string(), value.to_string());
                    self
                }

                pub fn from(&self) -> &str {
                    &self.from
                }

                pub fn to(&self) -> &str {
                    &self.to
                }

                pub fn attrs(&self) -> &HashMap<String, String> {
                    &self.attrs
                }
            }
        }
    }

    #[derive(Debug, PartialEq, Eq, Clone)]
    pub struct Graph {
        pub nodes: Vec<graph_items::node::Node>,
        pub edges: Vec<graph_items::edge::Edge>,
        pub attrs: HashMap<String, String>,
    }

    impl Graph {
        pub fn new() -> Self {
            Self {
                nodes: Vec::new(),
                edges: Vec::new(),
                attrs: HashMap::new(),
            }
        }

        pub fn with_nodes(mut self, nodes: &[graph_items::node::Node]) -> Self {
            self.nodes.extend_from_slice(nodes);
            self
        }

        pub fn with_edges(mut self, edges: &[graph_items::edge::Edge]) -> Self {
            self.edges.extend_from_slice(edges);
            self
        }

        pub fn with_attrs(mut self, attrs: &[(&str, &str)]) -> Self {
            for &(key, value) in attrs {
                self.attrs.insert(key.to_string(), value.to_string());
            }
            self
        }
    }
}
